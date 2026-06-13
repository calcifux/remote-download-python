"""Tests for :class:`remote_download.origins.httpx_origin.HttpxOrigin`."""

from __future__ import annotations

import io

import httpx
import pytest

from remote_download import RemoteDownload
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.httpx_origin import HttpxOrigin

URL = "https://api.example.com/files/report.pdf"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_success_copies_bytes_and_resolves_metadata() -> None:
    payload = b"the-downloaded-bytes"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=payload,
            headers={
                "Content-Type": "application/pdf",
                "Content-Disposition": 'attachment; filename="report.pdf"',
            },
        )

    origin = HttpxOrigin(URL, client=_client(handler))
    sink = io.BytesIO()
    result = RemoteDownload.from_(origin).write_to(sink)

    assert sink.getvalue() == payload
    assert result.content_type == "application/pdf"
    assert result.content_length == len(payload)
    assert result.filename == "report.pdf"
    assert result.bytes_transferred == len(payload)


def test_open_exposes_stream_and_metadata() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"hello", headers={"Content-Type": "text/plain"})

    origin = HttpxOrigin(URL, client=_client(handler))
    with origin.open() as content:
        assert content.content_type == "text/plain"
        assert content.stream.read() == b"hello"


def test_404_is_terminal() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    origin = HttpxOrigin(URL, client=_client(handler))
    with pytest.raises(TerminalDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_502_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502)

    origin = HttpxOrigin(URL, client=_client(handler))
    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_transport_error_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    origin = HttpxOrigin(URL, client=_client(handler))
    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_bearer_token_forwarded_as_authorization_header() -> None:
    captured: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, content=b"x")

    origin = HttpxOrigin(URL, bearer="tok", client=_client(handler))
    RemoteDownload.from_(origin).write_to(io.BytesIO())

    assert captured["auth"] == "Bearer tok"


def test_missing_url_raises_value_error() -> None:
    with pytest.raises(ValueError):
        HttpxOrigin("")
    with pytest.raises(ValueError):
        HttpxOrigin("   ")
