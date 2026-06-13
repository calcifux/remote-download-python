"""Tests for :class:`remote_download.content.RemoteContent` close semantics."""

from __future__ import annotations

import io

from remote_download.content import RemoteContent


class _ClosableBytesIO(io.BytesIO):
    """BytesIO that records how many times it has been closed."""

    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        super().close()


def test_close_closes_stream_and_runs_hook() -> None:
    raw = _ClosableBytesIO(b"data")
    ran: list[int] = []
    content = RemoteContent(raw, on_close=lambda: ran.append(1))

    content.close()

    assert raw.close_calls == 1
    assert ran == [1]


def test_close_is_idempotent() -> None:
    raw = _ClosableBytesIO(b"data")
    ran: list[int] = []
    content = RemoteContent(raw, on_close=lambda: ran.append(1))

    content.close()
    content.close()

    assert raw.close_calls == 1
    assert ran == [1]


def test_context_manager_closes_on_exit() -> None:
    raw = _ClosableBytesIO(b"x")
    ran: list[int] = []

    with RemoteContent(raw, on_close=lambda: ran.append(1)) as content:
        assert content.stream is raw

    assert raw.close_calls == 1
    assert ran == [1]


def test_cleanup_hook_failure_is_swallowed() -> None:
    raw = _ClosableBytesIO(b"x")

    def boom() -> None:
        raise RuntimeError("cleanup blew up")

    content = RemoteContent(raw, on_close=boom)

    content.close()  # must not raise

    assert raw.close_calls == 1


def test_into_stream_reads_then_closes_content() -> None:
    raw = _ClosableBytesIO(b"hello world")
    ran: list[int] = []
    content = RemoteContent(raw, on_close=lambda: ran.append(1))

    stream = content.into_stream()
    assert stream.read() == b"hello world"
    stream.close()

    assert raw.close_calls == 1
    assert ran == [1]


def test_metadata_attributes_are_exposed() -> None:
    content = RemoteContent(
        io.BytesIO(b""),
        content_type="text/plain",
        content_length=5,
        filename="f.txt",
    )

    assert content.content_type == "text/plain"
    assert content.content_length == 5
    assert content.filename == "f.txt"
