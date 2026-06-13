"""Fluent request that wraps an origin and consumes its content three ways."""

from __future__ import annotations

import os
from dataclasses import replace
from typing import IO

from .content import RemoteContent
from .exceptions import RetryableDownloadError
from .origin import DownloadOrigin
from .progress import ProgressListener
from .result import DownloadResult
from .stream import DEFAULT_CHUNK_SIZE, copy


class RemoteDownloadRequest:
    """Fluent request that wraps a :class:`~remote_download.origin.DownloadOrigin`.

    Exposes the canonical ways to consume the remote content:

    * :meth:`write_to` / :meth:`write_to_file` -- copy the full payload into a
      sink (or a file on disk) and release every resource. The common case.
    * :meth:`fetch` -- return the :class:`RemoteContent` with its metadata; the
      caller closes it (use it as a context manager).
    * :meth:`as_stream` -- return only a live binary stream; the caller closes
      it (closing it releases the connection and any provider resources).

    The decorators :meth:`chunk_size`, :meth:`on_progress` and :meth:`checksum`
    apply to :meth:`write_to` / :meth:`write_to_file`.

    The origin is opened on demand per consumption, so build a fresh request per
    download -- instances are not reusable.
    """

    def __init__(self, origin: DownloadOrigin) -> None:
        self._origin = origin
        self._chunk_size = DEFAULT_CHUNK_SIZE
        self._progress_listener: ProgressListener | None = None
        self._checksum_algorithm: str | None = None

    def chunk_size(self, chunk_size: int) -> RemoteDownloadRequest:
        """Override the copy buffer size in bytes (must be greater than zero)."""
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than zero")
        self._chunk_size = chunk_size
        return self

    def on_progress(self, listener: ProgressListener | None) -> RemoteDownloadRequest:
        """Register a progress callback fired once per chunk during the copy."""
        self._progress_listener = listener
        return self

    def checksum(self, algorithm: str | None) -> RemoteDownloadRequest:
        """Compute a checksum of the streamed bytes, exposed in the result.

        Common values: ``"md5"``, ``"sha256"`` (Java-style ``"SHA-256"`` also
        works). Pass ``None`` to disable.
        """
        self._checksum_algorithm = algorithm
        return self

    def write_to(self, sink: IO[bytes]) -> DownloadResult:
        """Open the origin, copy its full content into ``sink``, release resources.

        The sink is **not** closed (the caller owns it). Returns the transfer
        result enriched with the origin's content metadata.

        :raises RetryableDownloadError: on an I/O failure during the transfer.
        """
        with self._origin.open() as content:
            try:
                result = copy(
                    content.stream,
                    sink,
                    chunk_size=self._chunk_size,
                    total=content.content_length,
                    listener=self._progress_listener,
                    digest_algorithm=self._checksum_algorithm,
                )
            except OSError as exc:
                raise RetryableDownloadError(f"I/O error while streaming the download: {exc}") from exc
            return replace(
                result,
                content_type=content.content_type,
                content_length=content.content_length,
                filename=content.filename,
            )

    def write_to_file(self, path: str | os.PathLike[str]) -> DownloadResult:
        """Open the origin and copy its full content into the file at ``path``."""
        with open(path, "wb") as fh:
            return self.write_to(fh)

    def fetch(self) -> RemoteContent:
        """Open the origin and return its :class:`RemoteContent` (caller closes it)."""
        return self._origin.open()

    def as_stream(self) -> IO[bytes]:
        """Open the origin and return only a live binary stream (caller closes it).

        Closing the returned stream releases the underlying connection and any
        provider resources (SDK client, SSH session).
        """
        return self._origin.open().into_stream()
