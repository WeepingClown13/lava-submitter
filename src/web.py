"""Dependency-free HTTP frontend for rendering and submitting LAVA jobs."""

import argparse
import html
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from backend import JobParameters
from client import LavaClient, LavaError
from template import TemplateError


FRONTEND_PATH = Path(__file__).resolve().parent / "frontend" / "index.html"
RESULTS = {}
RESULTS_LOCK = threading.Lock()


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
    return content.replace("</main>", result + "</main>")


class RenderHandler(BaseHTTPRequestHandler):
    """Serve the form and process submitted values."""

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/":
            self.send_error(404)
            return
        query = parse_qs(parsed.query)
        token = query.get("result", [""])[-1]
        message, output, error = take_result(token) if token else ("", "", "")
        self._send(200, page(message, output, error, reset_url=bool(token)).encode())

    def do_POST(self):
        if self.path != "/render":
            self.send_error(404)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_form = self.rfile.read(length).decode("utf-8")
            form = parse_qs(raw_form, keep_blank_values=True)
            values = {name: entries[-1] for name, entries in form.items()}
            parameters = JobParameters.from_mapping(values)
            rendered, job = parameters.render()

            if "render" in form:
                token = store_result("Rendered YAML", rendered)
            else:
                job_id = LavaClient.from_environment().submit(job)
                token = store_result("Job submitted", "LAVA job ID: %s" % job_id)
        except (OSError, LavaError, TemplateError, ValueError) as exc:
            token = store_result(error=str(exc))
        self._redirect(token)

    def _redirect(self, token):
        location = "/?" + urlencode({"result": token})
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))


def build_parser():
    parser = argparse.ArgumentParser(description="Serve the LAVA job form")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    return parser


def serve():
    args = build_parser().parse_args()
    server = ThreadingHTTPServer((args.host, args.port), RenderHandler)
    print("Serving LAVA form at http://%s:%s/" % (args.host, args.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
