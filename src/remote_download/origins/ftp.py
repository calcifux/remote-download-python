"""Pure-stdlib FTP / FTPS download origin built on :mod:`ftplib`."""

from __future__ import annotations

import ftplib
import logging
from typing import IO, cast

from ..content import RemoteContent
from ..exceptions import RetryableDownloadError, TerminalDownloadError

logger = logging.getLogger(__name__)


def _extract_filename(path: str) -> str:
    slash = path.rfind("/")
    return path[slash + 1 :] if slash >= 0 else path


class FtpOrigin:
    """:class:`~remote_download.origin.DownloadOrigin` that reads a file over FTP / FTPS.

    Uses only the standard library (:mod:`ftplib`). Operates in passive mode by
    default -- the right setting behind a NAT / firewall, which covers most
    cloud workloads. Set ``secure=True`` for explicit FTPS (TLS) via
    :class:`ftplib.FTP_TLS`. Defaults to anonymous credentials.

    Error mapping: a permanent FTP reply (bad login, missing file -- 5xx codes)
    -> :class:`~remote_download.exceptions.TerminalDownloadError`; connection and
    transient failures -> :class:`~remote_download.exceptions.RetryableDownloadError`.
    """

    def __init__(
        self,
        *,
        host: str,
        path: str,
        port: int = 21,
        user: str = "anonymous",
        password: str = "anonymous@",
        secure: bool = False,
        passive: bool = True,
        connect_timeout: float = 30.0,
    ) -> None:
        if not host or not path:
            raise ValueError("FtpOrigin: host and path are required")
        self._host = host
        self._path = path
        self._port = port
        self._user = user
        self._password = password
        self._secure = secure
        self._passive = passive
        self._connect_timeout = connect_timeout

    def open(self) -> RemoteContent:
        """Connect, authenticate, open the file in binary mode, and wrap the body."""
        logger.debug(
            "[FtpOrigin] %s://%s@%s:%s%s",
            "ftps" if self._secure else "ftp",
            self._user,
            self._host,
            self._port,
            self._path,
        )

        ftp: ftplib.FTP = (
            ftplib.FTP_TLS(timeout=self._connect_timeout) if self._secure else ftplib.FTP(timeout=self._connect_timeout)
        )
        try:
            ftp.connect(self._host, self._port, timeout=self._connect_timeout)
            ftp.login(self._user, self._password)
            if self._secure:
                cast("ftplib.FTP_TLS", ftp).prot_p()
            ftp.set_pasv(self._passive)
            ftp.voidcmd("TYPE I")
            try:
                size = ftp.size(self._path)
            except ftplib.all_errors:
                size = None
            sock = ftp.transfercmd(f"RETR {self._path}")
        except ftplib.error_perm as exc:
            _quiet_close(ftp)
            raise TerminalDownloadError(f"FTP cannot read {self._path} on {self._host}") from exc
        except ftplib.all_errors as exc:
            _quiet_close(ftp)
            raise RetryableDownloadError(f"FTP error opening {self._host}:{self._port}{self._path}") from exc

        stream = sock.makefile("rb")

        def cleanup() -> None:
            # Best-effort -- the body has been delivered; finalise the session.
            for step in (stream.close, sock.close):
                try:
                    step()
                except OSError:
                    logger.debug("[FtpOrigin] ignored failure closing data stream", exc_info=True)
            try:
                ftp.voidresp()
            except ftplib.all_errors:
                logger.debug("[FtpOrigin] ignored failure reading final reply", exc_info=True)
            try:
                ftp.quit()
            except ftplib.all_errors:
                _quiet_close(ftp)

        return RemoteContent(
            stream=cast("IO[bytes]", stream),
            content_length=size,
            filename=_extract_filename(self._path),
            on_close=cleanup,
        )


def _quiet_close(ftp: ftplib.FTP) -> None:
    """Close the control connection, swallowing any error."""
    try:
        ftp.close()
    except ftplib.all_errors:
        logger.debug("[FtpOrigin] ignored failure closing control connection", exc_info=True)
