"""Tests for the metered copy loop in :mod:`remote_download.stream`."""

from __future__ import annotations

import hashlib
import io
from datetime import timedelta

from remote_download.stream import copy


def test_copies_all_bytes() -> None:
    data = b"the quick brown fox" * 1000
    sink = io.BytesIO()

    result = copy(io.BytesIO(data), sink, chunk_size=64)

    assert sink.getvalue() == data
    assert result.bytes_transferred == len(data)


def test_checksum_hex_matches_hashlib_sha256() -> None:
    data = b"hello world payload" * 50
    sink = io.BytesIO()

    result = copy(io.BytesIO(data), sink, digest_algorithm="sha256")

    assert result.checksum_hex == hashlib.sha256(data).hexdigest()
    assert result.checksum_algorithm == "sha256"


def test_java_style_algorithm_name_is_normalized() -> None:
    data = b"normalize me" * 64
    sink = io.BytesIO()

    result = copy(io.BytesIO(data), sink, digest_algorithm="SHA-256")

    assert result.checksum_hex == hashlib.sha256(data).hexdigest()
    # The originally requested name is preserved in the result.
    assert result.checksum_algorithm == "SHA-256"


def test_no_digest_yields_none_checksum() -> None:
    result = copy(io.BytesIO(b"payload"), io.BytesIO())

    assert result.checksum_hex is None
    assert result.checksum_algorithm is None


def test_progress_listener_receives_increasing_calls() -> None:
    data = b"x" * 10_000
    total = len(data)
    calls: list[tuple[int, int | None]] = []

    copy(
        io.BytesIO(data),
        io.BytesIO(),
        chunk_size=1024,
        total=total,
        listener=lambda read, t: calls.append((read, t)),
    )

    assert calls, "expected at least one progress callback"
    assert all(t == total for _, t in calls)
    read_values = [read for read, _ in calls]
    assert read_values == sorted(read_values)
    assert read_values[-1] == total


def test_progress_listener_total_is_none_when_unknown() -> None:
    seen_totals: list[int | None] = []

    copy(
        io.BytesIO(b"y" * 2048),
        io.BytesIO(),
        chunk_size=512,
        total=None,
        listener=lambda read, t: seen_totals.append(t),
    )

    assert seen_totals
    assert all(t is None for t in seen_totals)


def test_duration_is_timedelta() -> None:
    result = copy(io.BytesIO(b"payload"), io.BytesIO())

    assert isinstance(result.duration, timedelta)
    assert result.duration >= timedelta(0)
