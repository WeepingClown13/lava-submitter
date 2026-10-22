"""Dependency-free HTTP frontend for rendering and submitting LAVA jobs."""

import argparse
import html
import json
import hmac
import logging
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlparse

from backend import JobParameters, PreparedJob
from kernelci import KernelCIError
from client import LavaClient, LavaError
from template import TemplateError


FRONTEND_PATH = Path(__file__).resolve().parent / "frontend" / "index.html"
RESULTS = {}
RESULTS_LOCK = threading.Lock()
TERMINAL_STATUSES = {
    "complete", "completed", "finished", "incomplete", "canceled", "cancelled", "failed", "error"
}


def store_result(message="", output="", error=""):
    token = secrets.token_urlsafe(16)
    with RESULTS_LOCK:
        RESULTS[token] = (message, output, error)
    return token


def take_result(token):
    with RESULTS_LOCK:
        return RESULTS.pop(token, ("", "", ""))


def page(message="", output="", error="", reset_url=False):
    """Return the form page with an optional result message."""
    content = FRONTEND_PATH.read_text(encoding="utf-8")
    result = ""
    if message:
        result += "<h2>" + html.escape(message) + "</h2>"
    if error:
        result += "<p role=\"alert\">" + html.escape(error) + "</p>"
    if output:
        result += "<pre>" + html.escape(output) + "</pre>"
    if reset_url:
        result += '<script>history.replaceState(null, "", "/");</script>'
    if result:
        result = '<section id="server-result">' + result + '</section>'
    return content.replace("</main>", result + "</main>")


class ArtifactStore:
    """Keep submitted EFIESP directories available until job completion."""

    def __init__(self):
        self._items = {}
        self._lock = threading.Lock()

    def register(self, token, prepared):
        if prepared.artifact_dir is None:
            return
        with self._lock:
            self._items[token] = prepared

    def file(self, token, filename):
        with self._lock:
            prepared = self._items.get(token)
            if prepared is None or prepared.artifact_dir is None:
                return None
            root = prepared.artifact_dir.resolve()
            candidate = (root / filename).resolve()
            if root not in candidate.parents or not candidate.is_file():
                return None
            return candidate

    def cleanup(self, token):
        with self._lock:
            prepared = self._items.pop(token, None)
        if prepared is not None:
            prepared.cleanup()

    def cleanup_all(self):
        with self._lock:
            tokens = list(self._items)
        for token in tokens:
            self.cleanup(token)


def status_name(status):
    """Extract a normalized status name from LAVA's XML-RPC response."""
    if isinstance(status, dict):
        for key in ("job_status", "status", "state"):
            if key in status:
                return status_name(status[key])
    return str(status).strip().lower()


def watch_job(client, job_id, artifact_token, artifacts):
    """Remove artifacts after LAVA reports a terminal job status."""
    while True:
        try:
            status = status_name(client.job_status(job_id))
            if status in TERMINAL_STATUSES:
                artifacts.cleanup(artifact_token)
                return
        except LavaError:
            # Keep the files available while a transient status query fails.
            pass
        time.sleep(5)


class RenderHandler(BaseHTTPRequestHandler):
    """Serve the form, artifacts, and submitted-job results."""

    artifacts = ArtifactStore()
    public_url = "http://127.0.0.1:8080"
    auth_token = ""

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/artifacts/"):
            self._serve_artifact(parsed.path)
            return
        if parsed.path != "/":
            self.send_error(404)
            return
        query = parse_qs(parsed.query)
        token = query.get("result", [""])[-1]
        message, output, error = take_result(token) if token else ("", "", "")
        self._send(200, page(message, output, error, reset_url=bool(token)).encode())

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/artifacts/"):
            self._serve_artifact(parsed.path, head_only=True)
            return
        if parsed.path == "/":
            body = page().encode()
            self._send(200, b"", "text/html; charset=utf-8", content_length=len(body), head_only=True)
            return
        self.send_error(404)

    def _serve_artifact(self, path, head_only=False):
        parts = path.split("/", 3)
        if len(parts) != 4 or not parts[2] or not parts[3]:
            self.send_error(404)
            return
        token = unquote(parts[2])
        filename = unquote(parts[3])
        artifact = self.artifacts.file(token, filename)
        if artifact is None:
            self.send_error(404)
            return
        try:
            size = artifact.stat().st_size
            body = b"" if head_only else artifact.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self._send(200, body, "application/octet-stream", content_length=size, head_only=head_only)

    def do_POST(self):
        if self.path != "/render":
            self.send_error(404)
            return

        prepared = None
        artifact_token = None
        wants_json = "application/json" in self.headers.get("Accept", "")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_form = self.rfile.read(length).decode("utf-8")
            form = parse_qs(raw_form, keep_blank_values=True)
            values = {name: entries[-1] for name, entries in form.items()}
            provided_token = values.pop("token", "")
            if not hmac.compare_digest(provided_token, self.auth_token):
                if wants_json:
                    self._send_json(403, {"error": "Invalid authentication token"})
                else:
                    self._send(403, page(error="Invalid authentication token").encode())
                return
            parameters = JobParameters.from_mapping(values)

            render_only = "render" in form
            if render_only:
                prepared = parameters.prepare()
                if wants_json:
                    self._send_json(200, {"message": "Rendered YAML", "output": prepared.rendered})
                else:
                    token = store_result("Rendered YAML", prepared.rendered)
                    self._redirect(token)
                prepared.cleanup()
                return
            else:
                artifact_token = secrets.token_urlsafe(16)
                artifact_url = self.public_url.rstrip("/") + "/artifacts/" + artifact_token
                prepared = parameters.prepare(artifact_url)
                self.artifacts.register(artifact_token, prepared)
                job_id = LavaClient.from_environment().submit(prepared.job)
                if prepared.artifact_dir is not None:
                    client = LavaClient.from_environment()
                    threading.Thread(
                        target=watch_job,
                        args=(client, job_id, artifact_token, self.artifacts),
                        daemon=True,
                    ).start()
                token = store_result("Job submitted", "LAVA job ID: %s" % job_id)
        except (OSError, KernelCIError, LavaError, TemplateError, ValueError) as exc:
            if artifact_token is not None:
                self.artifacts.cleanup(artifact_token)
            elif prepared is not None:
                prepared.cleanup()
            if wants_json:
                self._send_json(400, {"error": str(exc)})
                return
            token = store_result(error=str(exc))
        self._redirect(token)

    def _send_json(self, status, value):
        body = json.dumps(value).encode()
        self._send(status, body, "application/json; charset=utf-8")

    def _redirect(self, token):
        location = "/?" + urlencode({"result": token})
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, status, body, content_type="text/html; charset=utf-8", content_length=None, head_only=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if content_type.startswith("text/html"):
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body) if content_length is None else content_length))
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))


def build_parser():
    parser = argparse.ArgumentParser(description="Serve the LAVA job form")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--public-url", help="base URL reachable by the LAVA server")
    return parser


def serve():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args()
    auth_token = os.environ.get("LAVA_SUBMITTER_TOKEN", "")
    if not auth_token:
        raise SystemExit("LAVA_SUBMITTER_TOKEN is required")
    server = ThreadingHTTPServer((args.host, args.port), RenderHandler)
    RenderHandler.auth_token = auth_token
    RenderHandler.public_url = args.public_url or "http://127.0.0.1:%s" % args.port
    print("Serving LAVA form at http://%s:%s/" % (args.host, args.port))
    if args.public_url:
        print("Serving job artifacts at %s/artifacts/<job>/" % args.public_url.rstrip("/"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        RenderHandler.artifacts.cleanup_all()
        server.server_close()


if __name__ == "__main__":
    serve()
