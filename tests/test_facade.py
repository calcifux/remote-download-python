"""Tests for the public :class:`RemoteDownload` facade and its ``from_`` routing."""

from __future__ import annotations

import io

from remote_download import RemoteDownload, RemoteDownloadRequest
from remote_download.content import RemoteContent
from remote_download.origins.http import HttpOrigin


class _FakeOrigin:
    """A bare-bones :class:`DownloadOrigin` used to check pass-through routing."""

    def __init__(self, data: bytes = b"hi") -> None:
        self._data = data

    def open(self) -> RemoteContent:
        return RemoteContent(
            io.BytesIO(self._data),
            content_type="text/plain",
            content_length=len(self._data),
            filename="f.txt",
        )


def test_from_url_wraps_in_http_origin() -> None:
    request = RemoteDownload.from_("http://x/y")

    assert isinstance(request, RemoteDownloadRequest)
    assert isinstance(request._origin, HttpOrigin)


def test_from_https_url_wraps_in_http_origin() -> None:
    request = RemoteDownload.from_("https://cdn.example.com/file.pdf")

    assert isinstance(request, RemoteDownloadRequest)
    assert isinstance(request._origin, HttpOrigin)


def test_from_origin_passes_through() -> None:
    origin = _FakeOrigin()

    request = RemoteDownload.from_(origin)

    assert isinstance(request, RemoteDownloadRequest)
    assert request._origin is origin


def test_from_origin_pass_through_writes_via_that_origin() -> None:
    sink = io.BytesIO()

    result = RemoteDownload.from_(_FakeOrigin(b"hello")).write_to(sink)

    assert sink.getvalue() == b"hello"
    assert result.bytes_transferred == 5
    assert result.content_type == "text/plain"
    assert result.filename == "f.txt"
