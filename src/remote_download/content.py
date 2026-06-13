"""The opened remote resource handed back by a :class:`~remote_download.origin.DownloadOrigin`."""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from types import TracebackType
from typing import IO, cast

logger = logging.getLogger(__name__)


class RemoteContent:
    """Wrapper for an opened remote resource: a live binary stream plus metadata.

    Couples the body stream with the metadata the origin could resolve (content
    type, length, suggested filename) and a single :meth:`close` that releases
    every underlying resource. Use it as a context manager::

        with RemoteDownload.from_(origin).fetch() as content:
            print(content.content_type, content.content_length)
            data = content.stream.read()

    Closing it closes the body stream and then runs the optional ``on_close``
    cleanup hook (which providers use to release SDK clients / SSH sessions).
    Hook failures are swallowed -- the body has already been delivered, so the
    stream close takes precedence.
    """

    __slots__ = ("_stream", "content_type", "content_length", "filename", "_on_close", "_closed")

    def __init__(
        self,
        stream: IO[bytes],
        *,
        content_type: str | None = None,
        content_length: int | None = None,
        filename: str | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self._stream = stream
        #: MIME type the origin advertised, or ``None``.
        self.content_type = content_type
        #: Content length in bytes the origin advertised, or ``None`` when unknown.
        self.content_length = content_length
        #: Suggested filename (from Content-Disposition or the object key), or ``None``.
        self.filename = filename
        self._on_close = on_close
        self._closed = False

    @property
    def stream(self) -> IO[bytes]:
        """Live binary stream of the remote resource. Read it, then close this content."""
        return self._stream

    def into_stream(self) -> IO[bytes]:
        """Detach a standalone stream that releases all resources on ``close()``.

        Unlike reading :attr:`stream` directly, closing the returned stream also
        runs the provider cleanup hook -- so callers that want only the bytes do
        not leak SDK clients / SSH sessions.
        """
        # _ManagedStream is an io.RawIOBase, which is not nominally IO[bytes].
        return cast("IO[bytes]", _ManagedStream(self))

    def __enter__(self) -> RemoteContent:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the body stream, then run the cleanup hook (best-effort)."""
        if self._closed:
            return
        self._closed = True
        try:
            self._stream.close()
        finally:
            if self._on_close is not None:
                try:
                    self._on_close()
                except Exception:  # noqa: BLE001 -- best-effort cleanup
                    logger.debug("[RemoteContent] ignored cleanup hook failure", exc_info=True)


class _ManagedStream(io.RawIOBase):
    """Read-only stream over a :class:`RemoteContent` that closes it (stream + hook) on ``close()``."""

    def __init__(self, content: RemoteContent) -> None:
        super().__init__()
        self._content = content

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray | memoryview) -> int:  # type: ignore[override]
        view = memoryview(b)
        chunk = self._content.stream.read(len(view))
        if not chunk:
            return 0
        n = len(chunk)
        view[:n] = chunk
        return n

    def close(self) -> None:
        if self.closed:
            return
        try:
            self._content.close()
        finally:
            super().close()
