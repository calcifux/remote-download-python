"""Tests for the FastAPI download adapter (uses TestClient, offline)."""

from __future__ import annotations

import io

from fastapi import FastAPI
from fastapi.testclient import TestClient

from remote_download.content import RemoteContent
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.integrations.fastapi import attachment, inline


class _Origin:
    def open(self) -> RemoteContent:
        return RemoteContent(
            io.BytesIO(b"file-bytes"),
            content_type="application/pdf",
            content_length=len(b"file-bytes"),
            filename="report.pdf",
        )


class _Failing:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def open(self) -> RemoteContent:
        raise self._exc


def _client(origin: object, *, kind: str = "attachment") -> TestClient:
    app = FastAPI()

    @app.get("/d")
    def download() -> object:
        return attachment(origin) if kind == "attachment" else inline(origin)

    return TestClient(app)


def test_attachment_streams_body_and_headers() -> None:
    response = _client(_Origin()).get("/d")

    assert response.status_code == 200
    assert response.content == b"file-bytes"
    assert response.headers["content-type"].startswith("application/pdf")
    assert "attachment" in response.headers["content-disposition"]
    assert "report.pdf" in response.headers["content-disposition"]


def test_inline_sets_inline_disposition() -> None:
    response = _client(_Origin(), kind="inline").get("/d")

    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("inline")


def test_terminal_maps_to_404() -> None:
    response = _client(_Failing(TerminalDownloadError("missing"))).get("/d")

    assert response.status_code == 404


def test_retryable_maps_to_502() -> None:
    response = _client(_Failing(RetryableDownloadError("later"))).get("/d")

    assert response.status_code == 502
