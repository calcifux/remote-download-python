"""Tests for the Flask download adapter (direct call, offline)."""

from __future__ import annotations

import io

import pytest
from werkzeug.exceptions import BadGateway, NotFound

from remote_download.content import RemoteContent
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.integrations.flask import attachment, inline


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


def test_attachment_streams_body_and_headers() -> None:
    response = attachment(_Origin())

    assert response.get_data() == b"file-bytes"
    assert response.mimetype == "application/pdf"
    assert "attachment" in response.headers["Content-Disposition"]
    assert "report.pdf" in response.headers["Content-Disposition"]


def test_inline_sets_inline_disposition() -> None:
    response = inline(_Origin())

    assert response.headers["Content-Disposition"].startswith("inline")


def test_terminal_aborts_404() -> None:
    with pytest.raises(NotFound):
        attachment(_Failing(TerminalDownloadError("missing")))


def test_retryable_aborts_502() -> None:
    with pytest.raises(BadGateway):
        attachment(_Failing(RetryableDownloadError("later")))
