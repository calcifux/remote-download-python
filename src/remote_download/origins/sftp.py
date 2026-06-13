"""SFTP download origin backed by paramiko (the ``[sftp]`` extra)."""

from __future__ import annotations

import logging
from types import TracebackType
from typing import IO, Protocol, cast, runtime_checkable

import paramiko

from ..content import RemoteContent
from ..exceptions import RetryableDownloadError, TerminalDownloadError

logger = logging.getLogger(__name__)

# Key types tried in order when authenticating with a private key file.
# DSS/DSA is intentionally omitted: it is insecure, deprecated, and removed in
# paramiko 5.x (no more paramiko.DSSKey).
_KEY_TYPES: tuple[type[paramiko.PKey], ...] = (
    paramiko.Ed25519Key,
    paramiko.ECDSAKey,
    paramiko.RSAKey,
)


def _extract_filename(path: str) -> str:
    slash = path.rfind("/")
    return path[slash + 1 :] if slash >= 0 else path


@runtime_checkable
class SftpSession(Protocol):
    """A connected, authenticated SFTP session exposing a ready client.

    Used as a context manager: ``__exit__`` releases the SFTP client and the
    underlying transport (best-effort). Internal seam that keeps the paramiko
    wiring out of :meth:`SftpOrigin.open`.
    """

    #: Ready paramiko ``SFTPClient``-like object for this session.
    client: paramiko.SFTPClient

    def __enter__(self) -> SftpSession: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    def close(self) -> None:
        """Release the SFTP client and the underlying transport (best-effort)."""
        ...


@runtime_checkable
class SftpConnector(Protocol):
    """Internal seam that connects + authenticates and hands back a session.

    The production implementation (:class:`_ParamikoConnector`) uses paramiko;
    tests inject a fake so :meth:`SftpOrigin.open`'s logic is unit-testable
    without a live server. Implementations should raise
    :class:`~remote_download.exceptions.TerminalDownloadError` on authentication
    failure and :class:`~remote_download.exceptions.RetryableDownloadError` on
    connection failure.
    """

    def connect(self) -> SftpSession:
        """Return a connected, authenticated session."""
        ...


class _ParamikoSession:
    """Owns a paramiko transport + SFTP client and releases both on close."""

    def __init__(self, client: paramiko.SFTPClient, transport: paramiko.Transport) -> None:
        self.client = client
        self._transport = transport

    def __enter__(self) -> _ParamikoSession:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the SFTP client then the transport (best-effort)."""
        try:
            self.client.close()
        except Exception:  # noqa: BLE001 -- best-effort cleanup
            logger.debug("[SftpOrigin] ignored SFTP client close failure", exc_info=True)
        try:
            self._transport.close()
        except Exception:  # noqa: BLE001 -- best-effort cleanup
            logger.debug("[SftpOrigin] ignored transport close failure", exc_info=True)


class _ParamikoConnector:
    """Production :class:`SftpConnector` backed by paramiko.

    Builds a :class:`paramiko.Transport`, starts the client, authenticates with
    a password or a private key file, and opens an ``SFTPClient``. The thin,
    hard-to-unit-test wiring lives here; the testable open logic stays in
    :class:`SftpOrigin` behind the :class:`SftpConnector` seam.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str | None,
        private_key_path: str | None,
        connect_timeout: float,
        auth_timeout: float,
    ) -> None:
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._private_key_path = private_key_path
        self._connect_timeout = connect_timeout
        self._auth_timeout = auth_timeout

    def connect(self) -> SftpSession:
        """Connect, authenticate and return a ready :class:`SftpSession`."""
        transport = paramiko.Transport((self._host, self._port))
        transport.auth_timeout = self._auth_timeout
        try:
            transport.start_client(timeout=self._connect_timeout)
            self._authenticate(transport)
            sftp = paramiko.SFTPClient.from_transport(transport)
            if sftp is None:  # pragma: no cover -- paramiko returns None only on a dead transport
                raise paramiko.SSHException("failed to open SFTP channel")
            return _ParamikoSession(sftp, transport)
        except BaseException:
            # Any failure before hand-off (incl. TerminalDownloadError from auth):
            # release the transport, then re-raise unchanged for open() to map.
            transport.close()
            raise

    def _authenticate(self, transport: paramiko.Transport) -> None:
        """Authenticate the transport, mapping auth failure to terminal."""
        try:
            if self._private_key_path is not None:
                transport.auth_publickey(self._user, self._load_key(self._private_key_path))
            else:
                transport.auth_password(self._user, self._password or "")
        except paramiko.AuthenticationException as exc:
            raise TerminalDownloadError(f"SFTP authentication failed for {self._user}@{self._host}") from exc

    @staticmethod
    def _load_key(path: str) -> paramiko.PKey:
        """Load a private key from ``path``, trying the supported key types."""
        last_error: Exception | None = None
        for key_type in _KEY_TYPES:
            try:
                return key_type.from_private_key_file(path)
            except paramiko.PasswordRequiredException as exc:
                # An encrypted key without a passphrase is a config error, not transient.
                raise TerminalDownloadError(f"SFTP private key {path} is encrypted (passphrase required)") from exc
            except paramiko.SSHException as exc:
                last_error = exc
        raise TerminalDownloadError(
            f"SFTP private key {path} could not be loaded as a supported key type"
        ) from last_error


class SftpOrigin:
    """:class:`~remote_download.origin.DownloadOrigin` that reads a file over SFTP.

    Authenticates with a password or a private key file. Authentication failures
    surface as :class:`~remote_download.exceptions.TerminalDownloadError`;
    connection and I/O failures as
    :class:`~remote_download.exceptions.RetryableDownloadError`.

    The connect/auth wiring lives behind the :class:`SftpConnector` seam
    (:class:`_ParamikoConnector` in production), keeping :meth:`open`
    unit-testable without a live server. The opened remote file outlives
    :meth:`open` -- the session is torn down only when the returned
    :class:`~remote_download.content.RemoteContent` is closed.
    """

    def __init__(
        self,
        *,
        host: str,
        user: str,
        path: str,
        port: int = 22,
        password: str | None = None,
        private_key_path: str | None = None,
        connect_timeout: float = 30.0,
        auth_timeout: float = 30.0,
        connector: SftpConnector | None = None,
    ) -> None:
        if not host or not user or not path:
            raise ValueError("SftpOrigin: host, user and path are required")
        if password is None and private_key_path is None and connector is None:
            raise ValueError("SftpOrigin: either password or private_key_path must be supplied")
        self._host = host
        self._port = port
        self._user = user
        self._path = path
        self._password = password
        self._private_key_path = private_key_path
        self._connect_timeout = connect_timeout
        self._auth_timeout = auth_timeout
        self._connector = connector

    def open(self) -> RemoteContent:
        """Connect, authenticate, open the remote file, and wrap the live body."""
        logger.debug("[SftpOrigin] read sftp://%s@%s:%s%s", self._user, self._host, self._port, self._path)

        connector = self._connector or _ParamikoConnector(
            host=self._host,
            port=self._port,
            user=self._user,
            password=self._password,
            private_key_path=self._private_key_path,
            connect_timeout=self._connect_timeout,
            auth_timeout=self._auth_timeout,
        )

        location = f"sftp://{self._host}:{self._port}{self._path}"
        # connect() may raise TerminalDownloadError on auth -> let it propagate.
        session = connector.connect()
        try:
            remote_file = session.client.open(self._path, "rb")
            try:
                size: int | None = session.client.stat(self._path).st_size
            except Exception:  # noqa: BLE001 -- size is best-effort metadata
                size = None
        except TerminalDownloadError:
            session.close()
            raise
        except paramiko.AuthenticationException as exc:
            session.close()
            raise TerminalDownloadError(f"SFTP authentication failed for {self._user}@{self._host}") from exc
        except (paramiko.SSHException, OSError, EOFError) as exc:
            session.close()
            raise RetryableDownloadError(f"SFTP error opening {location}") from exc

        def cleanup() -> None:
            # Best-effort -- the body has been delivered, so a teardown failure
            # cannot be surfaced to the caller.
            try:
                remote_file.close()
            except Exception:  # noqa: BLE001 -- best-effort cleanup
                logger.debug("[SftpOrigin] ignored failure closing remote file", exc_info=True)
            session.close()

        return RemoteContent(
            stream=cast("IO[bytes]", remote_file),
            content_length=size,
            filename=_extract_filename(self._path),
            on_close=cleanup,
        )
