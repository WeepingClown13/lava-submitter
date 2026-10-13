"""Small client for the LAVA XML-RPC API."""

import os
import time
import urllib.parse
import xmlrpc.client
from collections.abc import Mapping
from typing import Any, Self

import yaml


class LavaError(RuntimeError):
    """Raised when a LAVA operation fails."""


class LavaClient:
    """Submit jobs through LAVA's XML-RPC endpoint."""

    def __init__(self, server_url: str, username: str, token: str) -> None:
        if not (username and token):
            raise ValueError("username and token must not be empty")

        self.username = username
        self.token = token

        self.parse_url(server_url)
        self.create_server()

    def create_server(self) -> None:
        """Create the authenticated XML-RPC server proxy."""

        endpoint = self.url.geturl().rstrip("/")

        if not endpoint.endswith("/RPC2"):
            endpoint += "/RPC2"

        credentials = f"{urllib.parse.quote(self.username)}:{urllib.parse.quote(self.token)}"
        authenticated_url = endpoint.replace(
            f"{self.url.scheme}://", f"{self.url.scheme}://{credentials}@", 1
        )

        self._rpc = xmlrpc.client.ServerProxy(authenticated_url, allow_none=True)

    def parse_url(self, server_url: str) -> None:
        """Parse and validate a LAVA server URL."""

        if not server_url:
            raise ValueError("server_url must not be empty")

        parsed = urllib.parse.urlparse(server_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("server_url must be an HTTP(S) URL")

        self.url = parsed

    @classmethod
    def from_environment(cls) -> Self:
        """Create a client from LAVA_SERVER_URL, LAVA_USERNAME, and LAVA_TOKEN."""

        values = {
            "server_url": os.getenv("LAVA_SERVER_URL", ""),
            "username": os.getenv("LAVA_USERNAME", ""),
            "token": os.getenv("LAVA_TOKEN", ""),
        }

        missing = [name for name, value in values.items() if not value]
        if missing:
            raise LavaError("Missing environment variables: " + ", ".join(
                f"LAVA_{name.upper()}" for name in missing
            ))

        return cls(**values)

    def job_status(self, job_id: int) -> Any:
        """Return the current status reported by LAVA for a job."""
        try:
            return self._rpc.scheduler.job_status(job_id)
        except (OSError, xmlrpc.client.Error) as exc:
            raise LavaError(f"Could not query LAVA job {job_id}: {exc}") from exc

    def submit(self, job: str | Mapping[str, Any]) -> int:
        """Submit a YAML string or mapping and return the LAVA job ID."""

        job_yaml = job if isinstance(job, str) else yaml.safe_dump(job, sort_keys=False)

        try:
            job_id = self._rpc.scheduler.submit_job(job_yaml)
        except (OSError, xmlrpc.client.Error) as exc:
            raise LavaError(f"Could not submit LAVA job: {exc}") from exc

        try:
            return int(job_id)
        except (TypeError, ValueError) as exc:
            raise LavaError(f"LAVA returned an invalid job ID: {job_id!r}") from exc
