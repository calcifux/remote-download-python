"""Pure-stdlib HTTP/HTTPS download origin built on :mod:`urllib.request`."""

from __future__ import annotations

import base64
import logging
import re
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import IO, cast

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


class HttpOrigin:
    """:class:`~remote_download.origin.DownloadOrigin` that GETs a URL over HTTP(S).

    Uses only the standard library (:mod:`urllib.request`) -- no third-party
    dependencies. Follows redirects and supports custom request headers plus
    ``Bearer`` / ``Basic`` authentication. For automatic retries, NTLM, or
    authenticated proxies use ``HttpxOrigin`` (the ``[httpx]`` extra).

    Status mapping: ``2xx`` -> success; ``5xx`` and network / IO errors ->
    :class:`~remote_download.exceptions.RetryableDownloadError`; ``4xx`` ->
    :class:`~remote_download.exceptions.TerminalDownloadError`.

    Note: :mod:`urllib.request` uses a single socket timeout, so
    ``connect_timeout`` is accepted (for symmetry with ``HttpxOrigin``) but
    ``request_timeout`` is the operative bound applied to the connection.
    """

    def __init__(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        bearer: str | None = None,
        basic_auth: tuple[str, str] | None = None,
        connect_timeout: float = 30.0,
        request_timeout: float = 300.0,
    ) -> None:
        if not url or not url.strip():
            raise ValueError("HttpOrigin: url is required")
        self._url = url
        self._headers = dict(headers) if headers else {}
        self._bearer = bearer
        self._basic_auth = basic_auth
        self._connect_timeout = connect_timeout
        self._request_timeout = request_timeout

    def open(self) -> RemoteContent:
        """Issue the GET, validate the status, and wrap the live body."""
        logger.debug("[HttpOrigin] GET %s", self._url)

        headers = dict(self._headers)
        if self._bearer:
            headers["Authorization"] = f"Bearer {self._bearer}"
        elif self._basic_auth:
            user, password = self._basic_auth
            token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
            headers["Authorization"] = f"Basic {token}"

        request = urllib.request.Request(self._url, method="GET", headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=self._request_timeout)  # noqa: S310 -- caller-supplied URL by design
        except urllib.error.HTTPError as exc:
            status = exc.code
            try:
                exc.read()
            finally:
                exc.close()
            if status >= 500:
                raise RetryableDownloadError(f"HTTP {status} when requesting {self._url}") from exc
            raise TerminalDownloadError(f"HTTP {status} when requesting {self._url}") from exc
        except urllib.error.URLError as exc:
            raise RetryableDownloadError(f"I/O error when requesting {self._url}") from exc

        meta = response.headers
        return RemoteContent(
            # urlopen returns an http.client.HTTPResponse (an io.BufferedIOBase);
            # closing it releases the connection, so no extra cleanup hook.
            stream=cast("IO[bytes]", response),
            content_type=meta.get("Content-Type"),
            content_length=_parse_length(meta.get("Content-Length")),
            filename=_parse_filename(meta.get("Content-Disposition")),
        )
