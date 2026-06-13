"""End-to-end tests for :class:`remote_download.request.RemoteDownloadRequest`."""

from __future__ import annotations

import hashlib
import io
from datetime import timedelta
from pathlib import Path

import pytest

from remote_download.content import RemoteContent
from remote_download.facade import RemoteDownload


class FakeOrigin:
    """An origin that serves fixed bytes and records when its content is closed."""

    def __init__(
        self,
        data: bytes,
        *,
        content_type: str | None = None,
        content_length: int | None = -1,
        filename: str | None = None,
    ) -> None:
        self._data = data
        self._content_type = content_type
        self._content_length = len(data) if content_length == -1 else content_length
        self._filename = filename
        self.cleanup_ran = False

    def open(self) -> RemoteContent:
        def cleanup() -> None:
            self.cleanup_ran = True

        return RemoteContent(
            io.BytesIO(self._data),
            content_type=self._content_type,
            content_length=self._content_length,
            filename=self._filename,
            on_close=cleanup,
        )


def test_write_to_copies_bytes_and_enriches_result() -> None:
    origin = FakeOrigin(b"hello bytes", content_type="text/plain", filename="a.txt")
    sink = io.BytesIO()

    result = RemoteDownload.from_(origin).write_to(sink)

    assert sink.getvalue() == b"hello bytes"
    assert result.bytes_transferred == len(b"hello bytes")
    assert result.content_type == "text/plain"
    assert result.content_length == len(b"hello bytes")
    assert result.filename == "a.txt"
    assert origin.cleanup_ran is True


def test_write_to_file_writes_to_disk(tmp_path: Path) -> None:
    origin = FakeOrigin(b"<html>hi</html>", content_type="text/html")
    out = tmp_path / "page.html"

    result = RemoteDownload.from_(origin).write_to_file(out)

    assert out.read_bytes() == b"<html>hi</html>"
    assert result.bytes_transferred == len(b"<html>hi</html>")


def test_fetch_returns_content_and_closes_on_exit() -> None:
    origin = FakeOrigin(b"abc", content_type="application/octet-stream", content_length=3)

    with RemoteDownload.from_(origin).fetch() as content:
        assert content.content_type == "application/octet-stream"
        assert content.content_length == 3
        assert content.stream.read() == b"abc"

    assert origin.cleanup_ran is True


def test_as_stream_reads_then_releases_resources() -> None:
    origin = FakeOrigin(b"stream me")

    stream = RemoteDownload.from_(origin).as_stream()
    try:
        assert stream.read() == b"stream me"
    finally:
        stream.close()

    assert origin.cleanup_ran is True


def test_chunk_size_must_be_positive() -> None:
    with pytest.raises(ValueError):
        RemoteDownload.from_(FakeOrigin(b"x")).chunk_size(0)


def test_checksum_populates_algorithm_and_hex() -> None:
    data = b"checksum me please" * 32
    origin = FakeOrigin(data)

    result = RemoteDownload.from_(origin).checksum("sha256").write_to(io.BytesIO())

    assert result.checksum_algorithm == "sha256"
    assert result.checksum_hex == hashlib.sha256(data).hexdigest()


def test_result_duration_is_timedelta() -> None:
    result = RemoteDownload.from_(FakeOrigin(b"data")).write_to(io.BytesIO())

    assert isinstance(result.duration, timedelta)
    assert result.duration >= timedelta(0)


def test_on_progress_callback_fires_with_total() -> None:
    data = b"progress payload" * 100
    calls: list[tuple[int, int | None]] = []

    RemoteDownload.from_(FakeOrigin(data)).chunk_size(64).on_progress(
        lambda read, total: calls.append((read, total))
    ).write_to(io.BytesIO())

    assert calls
    assert calls[-1][0] == len(data)
    assert calls[-1][1] == len(data)


def test_on_progress_total_is_none_for_unknown_length() -> None:
    data = b"unknown length" * 100
    seen_totals: list[int | None] = []

    RemoteDownload.from_(FakeOrigin(data, content_length=None)).chunk_size(64).on_progress(
        lambda read, total: seen_totals.append(total)
    ).write_to(io.BytesIO())

    assert seen_totals
    assert all(total is None for total in seen_totals)
