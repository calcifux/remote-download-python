"""Tests for :class:`remote_download.result.DownloadResult` and the exception hierarchy."""

from __future__ import annotations

from datetime import timedelta

from remote_download.exceptions import (
    RemoteDownloadError,
    RetryableDownloadError,
    TerminalDownloadError,
)
from remote_download.result import DownloadResult


def test_bytes_per_second_computes_throughput() -> None:
    result = DownloadResult(bytes_transferred=2000, duration=timedelta(seconds=2))

    assert result.bytes_per_second == 1000


def test_bytes_per_second_is_zero_when_duration_none() -> None:
    result = DownloadResult(bytes_transferred=2000, duration=None)

    assert result.bytes_per_second == 0


def test_bytes_per_second_is_zero_for_zero_duration() -> None:
    result = DownloadResult(bytes_transferred=2000, duration=timedelta(0))

    assert result.bytes_per_second == 0


def test_retryable_download_error_is_remote_download_error() -> None:
    assert issubclass(RetryableDownloadError, RemoteDownloadError)
    assert isinstance(RetryableDownloadError("boom"), RemoteDownloadError)


def test_terminal_download_error_is_remote_download_error() -> None:
    assert issubclass(TerminalDownloadError, RemoteDownloadError)
    assert isinstance(TerminalDownloadError("boom"), RemoteDownloadError)
