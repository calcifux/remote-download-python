"""Tests for :class:`SftpOrigin` with a fake ``SftpConnector`` / session.

paramiko is never asked to open a real connection: a fake
:class:`SftpConnector` returns a fake :class:`SftpSession` (exposing a
:class:`~unittest.mock.MagicMock` ``.client`` and a recording ``close``)
injected via ``connector=``. Error mapping mirrors the source: ``connect()``
raising terminal propagates; ``client.open`` raising
:class:`paramiko.SSHException` or :class:`OSError` -> retryable. Constructor
validation: missing host/user/path -> ``ValueError``; no password, no private
key and no connector -> ``ValueError``.
"""

from __future__ import annotations

import io
import types
from unittest.mock import MagicMock

import paramiko
import pytest

from remote_download import RemoteDownload
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.sftp import SftpOrigin

_PATH = "/outgoing/report.pdf"
_BODY = b"hello sftp download"


class _FakeSession:
    """Fake :class:`SftpSession`: exposes a mock client and records ``close``."""

    def __init__(self, client: MagicMock) -> None:
        self.client = client
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _FakeConnector:
    """Fake :class:`SftpConnector` that hands back a prepared session."""

    def __init__(self, session: _FakeSession) -> None:
        self._session = session
        self.connect_calls = 0

    def connect(self) -> _FakeSession:
        self.connect_calls += 1
        return self._session


class _RaisingConnector:
    """Fake :class:`SftpConnector` whose :meth:`connect` raises."""

    def __init__(self, error: BaseException) -> None:
        self._error = error

    def connect(self) -> _FakeSession:
        raise self._error


def _client(body: bytes = _BODY) -> MagicMock:
    client = MagicMock(spec=paramiko.SFTPClient)
    client.open.return_value = io.BytesIO(body)
    client.stat.return_value = types.SimpleNamespace(st_size=len(body))
    return client


def _origin(connector: object) -> SftpOrigin:
    return SftpOrigin(host="sftp.example.com", user="alice", path=_PATH, connector=connector)


def test_success_copies_bytes_and_resolves_metadata() -> None:
    client = _client()
    session = _FakeSession(client)
    connector = _FakeConnector(session)

    sink = io.BytesIO()
    result = RemoteDownload.from_(_origin(connector)).write_to(sink)

    assert connector.connect_calls == 1
    client.open.assert_called_once_with(_PATH, "rb")
    assert sink.getvalue() == _BODY

    assert result.filename == "report.pdf"
    assert result.content_length == len(_BODY)
    assert result.bytes_transferred == len(_BODY)
    # The session is torn down once the content is consumed and closed.
    assert session.closed is True


def test_size_falls_back_to_none_when_stat_fails() -> None:
    client = _client()
    client.stat.side_effect = OSError("no stat")
    connector = _FakeConnector(_FakeSession(client))

    with RemoteDownload.from_(_origin(connector)).fetch() as content:
        assert content.content_length is None
        assert content.filename == "report.pdf"
        assert content.stream.read() == _BODY


def test_connector_terminal_error_propagates() -> None:
    connector = _RaisingConnector(TerminalDownloadError("auth failed"))

    with pytest.raises(TerminalDownloadError):
        RemoteDownload.from_(_origin(connector)).write_to(io.BytesIO())


def test_open_sshexception_maps_to_retryable_and_closes_session() -> None:
    client = MagicMock(spec=paramiko.SFTPClient)
    client.open.side_effect = paramiko.SSHException("channel closed")
    session = _FakeSession(client)
    connector = _FakeConnector(session)

    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(_origin(connector)).write_to(io.BytesIO())
    assert session.closed is True


def test_open_oserror_maps_to_retryable_and_closes_session() -> None:
    client = MagicMock(spec=paramiko.SFTPClient)
    client.open.side_effect = OSError("connection reset")
    session = _FakeSession(client)
    connector = _FakeConnector(session)

    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(_origin(connector)).write_to(io.BytesIO())
    assert session.closed is True


def test_missing_host_raises_value_error() -> None:
    with pytest.raises(ValueError):
        SftpOrigin(host="", user="alice", path=_PATH, connector=_FakeConnector(_FakeSession(MagicMock())))


def test_missing_user_raises_value_error() -> None:
    with pytest.raises(ValueError):
        SftpOrigin(host="h", user="", path=_PATH, connector=_FakeConnector(_FakeSession(MagicMock())))


def test_missing_path_raises_value_error() -> None:
    with pytest.raises(ValueError):
        SftpOrigin(host="h", user="alice", path="", connector=_FakeConnector(_FakeSession(MagicMock())))


def test_no_auth_source_and_no_connector_raises_value_error() -> None:
    with pytest.raises(ValueError):
        SftpOrigin(host="h", user="alice", path=_PATH)
