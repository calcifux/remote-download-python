"""Tests for the Django download adapter (settings configured in-process, offline)."""

from __future__ import annotations

import io

import django
import pytest
from django.conf import settings

if not settings.configured:
    settings.configure(DEBUG=True, ALLOWED_HOSTS=["*"], DEFAULT_CHARSET="utf-8")
    django.setup()

from django.http import Http404  # noqa: E402 -- import after settings.configure()

from remote_download.content import RemoteContent  # noqa: E402
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError  # noqa: E402
from remote_download.integrations.django import attachment, inline  # noqa: E402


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

    assert b"".join(response.streaming_content) == b"file-bytes"
    assert response["Content-Type"].startswith("application/pdf")
    assert "attachment" in response["Content-Disposition"]
    assert "report.pdf" in response["Content-Disposition"]


def test_inline_sets_inline_disposition() -> None:
    response = inline(_Origin())

    assert response["Content-Disposition"].startswith("inline")


def test_terminal_raises_404() -> None:
    with pytest.raises(Http404):
        attachment(_Failing(TerminalDownloadError("missing")))


def test_retryable_returns_502() -> None:
    response = attachment(_Failing(RetryableDownloadError("later")))

    assert response.status_code == 502
