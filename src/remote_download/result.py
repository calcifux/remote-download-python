"""Outcome of a download transfer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True, slots=True)
class DownloadResult:
    """Outcome of a :meth:`~remote_download.request.RemoteDownloadRequest.write_to` call.

    Aggregates the numeric transfer stats (bytes, duration, optional checksum)
    measured by the copy loop with the resolved content metadata (type, length,
    filename) that the origin advertised.

    The copy loop builds it with the transfer stats; the request enriches a copy
    (via :func:`dataclasses.replace`) with the metadata read from the
    :class:`~remote_download.content.RemoteContent`.
    """

    #: Total number of bytes copied from the origin to the destination sink.
    bytes_transferred: int = 0

    #: Wall-clock time spent on the copy phase (excluding origin open / auth).
    duration: timedelta | None = None

    #: Checksum algorithm computed over the streamed bytes, or ``None``.
    checksum_algorithm: str | None = None

    #: Lower-case hex checksum digest, or ``None`` if none requested.
    checksum_hex: str | None = None

    #: MIME type the origin advertised, or ``None``.
    content_type: str | None = None

    #: Content length the origin advertised, or ``None`` when unknown.
    content_length: int | None = None

    #: Suggested filename resolved from the origin, or ``None``.
    filename: str | None = None

    @property
    def bytes_per_second(self) -> int:
        """Effective throughput in bytes/second; ``0`` if duration is zero/None."""
        if self.duration is None:
            return 0
        millis = self.duration / timedelta(milliseconds=1)
        if millis <= 0:
            return 0
        return int(self.bytes_transferred * 1000 / millis)
