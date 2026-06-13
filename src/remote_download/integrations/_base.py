"""Framework-neutral helper that turns an origin into a streamable HTTP body.

No web framework is imported here. :func:`prepare` opens the origin, resolves
the response metadata (content type, length, filename) and returns a generator
that yields the body in chunks and releases every resource when exhausted. The
per-framework adapters wrap this and map the library's exceptions to that
framework's HTTP error type.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import quote

from ..facade import RemoteDownload
from ..origin import DownloadOrigin

_CHUNK_SIZE = 64 * 1024


@dataclass(frozen=True, slots=True)
class StreamedDownload:
    """A ready-to-serve streaming body plus the headers a response should carry."""

    #: Generator that yields the body in chunks and closes the origin on exhaustion.
    chunks: Iterator[bytes]
    #: MIME type for the response (never ``None``; falls back to octet-stream).
    media_type: str
    #: Response headers (``Content-Disposition`` / ``Content-Length`` when known).
    headers: dict[str, str]
    #: Suggested filename, or ``None``.
    filename: str | None


def prepare(
    origin: DownloadOrigin,
    *,
    disposition: str | None = "attachment",
    filename: str | None = None,
    chunk_size: int = _CHUNK_SIZE,
) -> StreamedDownload:
    """Open ``origin`` and build a :class:`StreamedDownload` ready to serve.

    ``disposition`` is ``"attachment"`` (force download), ``"inline"`` (display
    in the browser), or ``None`` (omit the header). A non-``None`` ``filename``
    overrides the one resolved from the origin.

    :raises RetryableDownloadError: transient open failure (caller maps to 5xx).
    :raises TerminalDownloadError: permanent open failure (caller maps to 4xx).
    """
    content = RemoteDownload.from_(origin).fetch()
    name = filename or content.filename

    def chunks() -> Iterator[bytes]:
        try:
            while chunk := content.stream.read(chunk_size):
                yield chunk
        finally:
            content.close()

    headers: dict[str, str] = {}
    if disposition and name:
        headers["Content-Disposition"] = f"{disposition}; filename*=UTF-8''{quote(name)}"
    if content.content_length is not None:
        headers["Content-Length"] = str(content.content_length)

    return StreamedDownload(
        chunks=chunks(),
        media_type=content.content_type or "application/octet-stream",
        headers=headers,
        filename=name,
    )
