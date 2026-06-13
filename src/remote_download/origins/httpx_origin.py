"""Enterprise HTTP(S) download origin backed by ``httpx`` (retries/auth/proxy)."""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterator, Mapping
from typing import IO, cast

import httpx

from ..content import RemoteContent
from ..exceptions import RetryableDownloadError, TerminalDownloadError

logger = logging.getLogger(__name__)

# Best-effort filename extraction from a Content-Disposition header. Handles
# plain and RFC 5987-style (filename*=UTF-8''...) values.
_FILENAME_RE = re.compile(r"""filename\*?=(?:UTF-8'')?"?([^";]+)"?""", re.IGNORECASE)


def _parse_filename(content_disposition: str | None) -> str | None:
    if not content_disposition:
        return None
    match = _FILENAME_RE.search(content_disposition)
    return match.group(1).strip() if match else None


def _parse_length(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


class _HttpxStream(io.RawIOBase):
    """Read-only adapter that exposes an ``httpx`` byte iterator as a stream.

    ``httpx`` streaming responses are consumed through ``iter_bytes()`` -- an
    iterator with no ``read`` method that yields the decoded body. This wraps it
    so the copy loop can call ``read(size)``; the underlying response and client
    are released separately by the content's ``on_close`` hook.
    """

    def __init__(self, chunks: Iterator[bytes]) -> None:
        super().__init__()
        self._it = iter(chunks)
        self._buffer = b""

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray | memoryview) -> int:  # type: ignore[override]
        view = memoryview(b)
        if not self._buffer:
            try:
                self._buffer = next(self._it)
            except StopIteration:
                return 0
        n = min(len(view), len(self._buffer))
        view[:n] = self._buffer[:n]
        self._buffer = self._buffer[n:]
        return n


class HttpxOrigin:
    """:class:`~remote_download.origin.DownloadOrigin` that GETs a URL via ``httpx``.

    The richer twin of the stdlib ``HttpOrigin``: on top of a plain ``GET`` it
    adds transport-level retries, ``Bearer`` / ``Basic`` auth, granular connect
    and response timeouts and an optional forward proxy.

    Status mapping: ``2xx`` -> success; ``5xx`` plus timeouts and transport
    errors -> :class:`~remote_download.exceptions.RetryableDownloadError`;
    ``4xx`` -> :class:`~remote_download.exceptions.TerminalDownloadError`.

    Pass an existing :class:`httpx.Client` to reuse a pool / share configuration;
    otherwise one is built per download from the timeout, retry and proxy
    settings and closed when the returned content is closed.
    """

    def __init__(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        bearer: str | None = None,
        basic_auth: tuple[str, str] | None = None,
        retries: int = 3,
        connect_timeout: float = 30.0,
        response_timeout: float = 300.0,
        proxy: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        if not url or not url.strip():
            raise ValueError("HttpxOrigin: url is required")
        self._url = url
        self._headers = dict(headers) if headers else {}
        self._bearer = bearer
        self._basic_auth = basic_auth
        self._retries = retries
        self._connect_timeout = connect_timeout
        self._response_timeout = response_timeout
        self._proxy = proxy
        self._client = client

    def open(self) -> RemoteContent:
        """Issue the GET, validate the status, and wrap the live body."""
        logger.debug("[HttpxOrigin] GET %s", self._url)

        owns_client = self._client is None
        client = self._client or httpx.Client(
            transport=httpx.HTTPTransport(retries=self._retries),
            timeout=httpx.Timeout(self._response_timeout, connect=self._connect_timeout),
            proxy=self._proxy,
            auth=self._basic_auth,
        )

        headers = dict(self._headers)
        if self._bearer:
            headers["Authorization"] = f"Bearer {self._bearer}"

        request = client.build_request("GET", self._url, headers=headers)
        try:
            response = client.send(request, stream=True)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if owns_client:
                client.close()
            raise RetryableDownloadError(f"I/O error when requesting {self._url}") from exc
        except httpx.HTTPError as exc:
            if owns_client:
                client.close()
            raise RetryableDownloadError(f"HTTP error when requesting {self._url}") from exc

        status = response.status_code
        if status >= 400:
            response.close()
            if owns_client:
                client.close()
            if status >= 500:
                raise RetryableDownloadError(f"HTTP {status} when requesting {self._url}")
            raise TerminalDownloadError(f"HTTP {status} when requesting {self._url}")

        content_type = response.headers.get("Content-Type")
        content_length = _parse_length(response.headers.get("Content-Length"))
        filename = _parse_filename(response.headers.get("Content-Disposition"))

        # When the caller closes the RemoteContent both the HTTP response and an
        # owned client must be released to free pooled connections. Each close is
        # best-effort -- a failure here cannot surface to the consumer because
        # the body has already been delivered.
        def cleanup() -> None:
            try:
                response.close()
            except Exception:  # noqa: BLE001 -- best-effort cleanup
                logger.debug("[HttpxOrigin] ignored failure closing response", exc_info=True)
            if owns_client:
                try:
                    client.close()
                except Exception:  # noqa: BLE001 -- best-effort cleanup
                    logger.debug("[HttpxOrigin] ignored failure closing client", exc_info=True)

        return RemoteContent(
            # _HttpxStream is an io.RawIOBase, which is not nominally IO[bytes].
            stream=cast("IO[bytes]", _HttpxStream(response.iter_bytes())),
            content_type=content_type,
            content_length=content_length,
            filename=filename,
            on_close=cleanup,
        )
