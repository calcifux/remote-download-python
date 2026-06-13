"""Tests for the framework-neutral integration helper (no web framework needed)."""

from __future__ import annotations

import io

from remote_download.content import RemoteContent
from remote_download.integrations._base import prepare


class _Origin:
    def __init__(
        self, data: bytes = b"file-bytes", content_type: str = "application/pdf", filename: str = "report.pdf"
    ) -> None:
        self._data = data
        self._content_type = content_type
        self._filename = filename

    def open(self) -> RemoteContent:
        return RemoteContent(
            io.BytesIO(self._data),
            content_type=self._content_type,
            content_length=len(self._data),
            filename=self._filename,
        )


def test_prepare_streams_body_and_builds_headers() -> None:
    streamed = prepare(_Origin())

    assert b"".join(streamed.chunks) == b"file-bytes"
    assert streamed.media_type == "application/pdf"
    assert "attachment" in streamed.headers["Content-Disposition"]
    assert "report.pdf" in streamed.headers["Content-Disposition"]
    assert streamed.headers["Content-Length"] == str(len(b"file-bytes"))
    assert streamed.filename == "report.pdf"


def test_prepare_inline_and_filename_override() -> None:
    streamed = prepare(_Origin(), disposition="inline", filename="custom.bin")

    assert streamed.headers["Content-Disposition"].startswith("inline")
    assert "custom.bin" in streamed.headers["Content-Disposition"]
    assert streamed.filename == "custom.bin"


def test_prepare_no_disposition_omits_header() -> None:
    streamed = prepare(_Origin(), disposition=None)

    assert "Content-Disposition" not in streamed.headers
