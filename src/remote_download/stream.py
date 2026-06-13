"""Internal copy loop that streams an origin's bytes into a destination sink.

Python port of the Java ``StreamWriter``: copies bytes in fixed-size chunks,
flushing after every write so the destination (typically an HTTP response)
starts emitting bytes as they arrive from the origin instead of waiting for the
full payload. Optionally computes a digest and fires a
:data:`~remote_download.progress.ProgressListener` after each chunk.

Downloads are writer-driven -- we own the copy loop -- which is the mirror image
of remote-upload, where the target SDK pulls bytes through a metered reader.
"""

from __future__ import annotations

import hashlib
import time
from datetime import timedelta
from typing import IO

from .progress import ProgressListener
from .result import DownloadResult

#: Buffer size used by the copy loop when none is supplied (8 KiB).
DEFAULT_CHUNK_SIZE = 8 * 1024


def _new_digest(algorithm: str) -> hashlib._Hash:
    """Build a hashlib digest, tolerating Java-style names like ``"SHA-256"``.

    Tries the name verbatim first, then a normalized form (lower-cased, dashes
    removed) so both ``"sha256"`` and ``"SHA-256"`` work.

    :raises ValueError: if the algorithm is not supported by hashlib.
    """
    try:
        return hashlib.new(algorithm)
    except ValueError:
        normalized = algorithm.lower().replace("-", "")
        try:
            return hashlib.new(normalized)
        except ValueError as exc:
            raise ValueError(f"Unsupported digest algorithm: {algorithm!r}") from exc


def copy(
    source: IO[bytes],
    sink: IO[bytes],
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    total: int | None = None,
    listener: ProgressListener | None = None,
    digest_algorithm: str | None = None,
) -> DownloadResult:
    """Copy the full contents of ``source`` into ``sink`` and return the stats.

    Flushes ``sink`` after every chunk so the payload is forwarded incrementally.
    When ``digest_algorithm`` is set the streamed bytes are hashed and the hex
    digest lands in the returned :class:`DownloadResult`. When ``listener`` is
    set it is invoked once per chunk with the running byte counter.

    Neither stream is closed here -- the caller owns both lifecycles.
    """
    digest = _new_digest(digest_algorithm) if digest_algorithm else None
    start = time.perf_counter()
    count = 0
    while True:
        chunk = source.read(chunk_size)
        if not chunk:
            break
        sink.write(chunk)
        sink.flush()
        count += len(chunk)
        if digest is not None:
            digest.update(chunk)
        if listener is not None:
            listener(count, total)
    elapsed = timedelta(seconds=time.perf_counter() - start)
    return DownloadResult(
        bytes_transferred=count,
        duration=elapsed,
        checksum_algorithm=digest_algorithm if digest is not None else None,
        checksum_hex=digest.hexdigest() if digest is not None else None,
    )
