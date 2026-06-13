"""The download port: a source that can produce a stream of bytes."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .content import RemoteContent


@runtime_checkable
class DownloadOrigin(Protocol):
    """Universal abstraction for any remote resource that produces bytes.

    Each backend (HTTP, S3, Azure, GCS, SFTP, FTP) supplies its own
    implementation; consumers read bytes through the same API regardless of
    where they originate. Custom sources only need a single ``open`` method.

    Implementations open the resource and return a
    :class:`~remote_download.content.RemoteContent` whose stream is **owned by
    the caller** -- the request (or the caller of ``fetch`` / ``as_stream``)
    closes it, which releases the connection / SDK client.

    Implementations should translate provider failures into
    :class:`~remote_download.exceptions.RetryableDownloadError` (transient) or
    :class:`~remote_download.exceptions.TerminalDownloadError` (permanent) so
    callers can decide whether to retry.
    """

    def open(self) -> RemoteContent:
        """Open the resource and return its live content + resolved metadata."""
        ...
