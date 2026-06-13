"""Progress callback type."""

from __future__ import annotations

from collections.abc import Callable

#: Callback invoked once per chunk as the remote body is copied to the sink.
#:
#: Receives ``(bytes_read, total_bytes)`` where ``total_bytes`` is ``None`` when
#: the origin did not advertise a content length (chunked HTTP responses, some
#: SFTP / FTP servers)::
#:
#:     def on_progress(read: int, total: int | None) -> None:
#:         pct = (read * 100 // total) if total else -1
#:         print(f"downloaded {read} / {total} bytes ({pct}%)")
#:
#:     RemoteDownload.from_(origin).on_progress(on_progress).write_to(out)
ProgressListener = Callable[[int, "int | None"], None]
