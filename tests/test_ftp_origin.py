"""Tests for :class:`FtpOrigin` with a monkeypatched ``ftplib.FTP`` (offline).

``ftplib`` is never asked to open a real connection: a fake FTP client stands in
for ``ftplib.FTP`` and serves bytes from an in-memory buffer. Error mapping: a
permanent reply (``error_perm``) -> terminal; a connection error -> retryable.
"""

from __future__ import annotations

import ftplib
import io
from typing import Any

import pytest

from remote_download import RemoteDownload
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.ftp import FtpOrigin


class _FakeSock:
    """Stand-in for the data socket returned by ``transfercmd``."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self.closed = False

    def makefile(self, mode: str) -> io.BytesIO:
        return io.BytesIO(self._data)

    def close(self) -> None:
        self.closed = True


class _FakeFTP:
    """Minimal fake of the methods :class:`FtpOrigin` calls on an ``ftplib.FTP``."""

    def __init__(
        self,
        *,
        data: bytes = b"ftp-bytes-payload",
        size: int | None = None,
        login_error: Exception | None = None,
        connect_error: Exception | None = None,
    ) -> None:
        self._data = data
        self._size = size if size is not None else len(data)
        self._login_error = login_error
        self._connect_error = connect_error
        self.quit_called = False
        self.closed = False

    def connect(self, host: str, port: int = 0, timeout: float | None = None) -> None:
        if self._connect_error is not None:
            raise self._connect_error

    def login(self, user: str = "", passwd: str = "") -> None:
        if self._login_error is not None:
            raise self._login_error

    def set_pasv(self, val: bool) -> None: ...

    def voidcmd(self, cmd: str) -> str:
        return "200 ok"

    def size(self, path: str) -> int:
        return self._size

    def transfercmd(self, cmd: str) -> _FakeSock:
        return _FakeSock(self._data)

    def voidresp(self) -> str:
        return "226 done"

    def quit(self) -> None:
        self.quit_called = True

    def close(self) -> None:
        self.closed = True


def _patch(monkeypatch: pytest.MonkeyPatch, fake: _FakeFTP) -> None:
    def factory(*args: Any, **kwargs: Any) -> _FakeFTP:
        return fake

    monkeypatch.setattr(ftplib, "FTP", factory)


def test_success_streams_body_and_finalises_session(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeFTP(data=b"ftp-payload-bytes")
    _patch(monkeypatch, fake)

    origin = FtpOrigin(host="ftp.example.com", path="/pub/file.zip")

    sink = io.BytesIO()
    result = RemoteDownload.from_(origin).write_to(sink)

    assert sink.getvalue() == b"ftp-payload-bytes"
    assert result.bytes_transferred == len(b"ftp-payload-bytes")
    assert result.content_length == len(b"ftp-payload-bytes")
    assert result.filename == "file.zip"
    # The session was finalised on close (voidresp + quit).
    assert fake.quit_called is True


def test_login_failure_maps_to_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeFTP(login_error=ftplib.error_perm("530 login incorrect"))
    _patch(monkeypatch, fake)

    origin = FtpOrigin(host="ftp.example.com", path="/pub/file.zip", user="bad", password="bad")

    with pytest.raises(TerminalDownloadError):
        origin.open()


def test_connection_failure_maps_to_retryable(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeFTP(connect_error=OSError("connection refused"))
    _patch(monkeypatch, fake)

    origin = FtpOrigin(host="ftp.example.com", path="/pub/file.zip")

    with pytest.raises(RetryableDownloadError):
        origin.open()


def test_missing_host_raises_value_error() -> None:
    with pytest.raises(ValueError):
        FtpOrigin(host="", path="/pub/file.zip")


def test_missing_path_raises_value_error() -> None:
    with pytest.raises(ValueError):
        FtpOrigin(host="ftp.example.com", path="")
