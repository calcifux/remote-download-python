"""Tests for :class:`HttpOrigin` against a real local ``http.server``.

A background ``HTTPServer`` with a custom ``do_GET`` handler serves a body with
metadata headers and replies with status codes that exercise the success /
terminal / retryable mappings. No real network.
"""

from __future__ import annotations

import io
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.http import HttpOrigin

#: Shared structure the handler fills with the details of the last GET request.
RECEIVED: dict[str, Any] = {}

_BODY = b"the-downloaded-bytes"


class _Handler(BaseHTTPRequestHandler):
    """Routes GETs by path to drive each status mapping."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler name
        RECEIVED.clear()
        RECEIVED["path"] = self.path
        RECEIVED["headers"] = {k: v for k, v in self.headers.items()}

        if self.path.endswith("/notfound"):
            self.send_response(404)
            self.end_headers()
            return
        if self.path.endswith("/unavailable"):
            self.send_response(503)
            self.end_headers()
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(_BODY)))
        self.send_header("Content-Disposition", 'attachment; filename="report.pdf"')
        self.end_headers()
        self.wfile.write(_BODY)


@pytest.fixture()
def server() -> Any:
    """Run a throwaway HTTP server on an ephemeral port for one test."""
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    RECEIVED.clear()
    try:
        host, port = httpd.server_address[0], httpd.server_address[1]
        yield f"http://{host}:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_success_streams_body_and_resolves_metadata(server: str) -> None:
    origin = HttpOrigin(f"{server}/files/report.pdf")

    sink = io.BytesIO()
    with origin.open() as content:
        assert content.content_type == "application/pdf"
        assert content.content_length == len(_BODY)
        assert content.filename == "report.pdf"
        sink.write(content.stream.read())

    assert sink.getvalue() == _BODY


def test_notfound_maps_to_terminal(server: str) -> None:
    origin = HttpOrigin(f"{server}/notfound")

    with pytest.raises(TerminalDownloadError):
        origin.open()


def test_unavailable_maps_to_retryable(server: str) -> None:
    origin = HttpOrigin(f"{server}/unavailable")

    with pytest.raises(RetryableDownloadError):
        origin.open()


def test_connection_refused_maps_to_retryable() -> None:
    # Port 1 is privileged and unbound: the connect attempt fails outright.
    origin = HttpOrigin("http://localhost:1/file")

    with pytest.raises(RetryableDownloadError):
        origin.open()


def test_bearer_and_custom_header_are_sent(server: str) -> None:
    origin = HttpOrigin(
        f"{server}/secure/object",
        bearer="tok",
        headers={"X-Foo": "bar"},
    )

    with origin.open() as content:
        content.stream.read()

    assert RECEIVED["headers"]["Authorization"] == "Bearer tok"
    assert RECEIVED["headers"]["X-Foo"] == "bar"


def test_blank_url_raises_value_error() -> None:
    with pytest.raises(ValueError):
        HttpOrigin(" ")
