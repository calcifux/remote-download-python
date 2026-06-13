"""Tests for :class:`remote_download.origins.gcs.GcsOrigin` with an injected mock client."""

from __future__ import annotations

import io

import pytest
from google.api_core import exceptions as gcs_exceptions

from remote_download import RemoteDownload
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.gcs import GcsOrigin

PAYLOAD = b"hello gcs world"


def _client(blob: object | None = None) -> object:
    """Build a mock storage client whose ``bucket(b).get_blob(o)`` yields ``blob``."""
    from unittest.mock import MagicMock

    if blob is None:
        blob = MagicMock()
        blob.content_type = "image/jpeg"
        blob.size = len(PAYLOAD)
        blob.open.return_value = io.BytesIO(PAYLOAD)
    client = MagicMock()
    client.bucket.return_value.get_blob.return_value = blob
    return client


def test_write_to_copies_bytes_and_result_fields() -> None:
    client = _client()
    origin = GcsOrigin(bucket="my-bucket", object_name="tenant/1/photo.jpg", client=client)

    sink = io.BytesIO()
    result = RemoteDownload.from_(origin).write_to(sink)

    client.bucket.assert_called_once_with("my-bucket")
    client.bucket.return_value.get_blob.assert_called_once_with("tenant/1/photo.jpg")

    assert sink.getvalue() == PAYLOAD
    assert result.content_type == "image/jpeg"
    assert result.content_length == len(PAYLOAD)
    assert result.filename == "photo.jpg"
    assert result.bytes_transferred == len(PAYLOAD)


def test_open_exposes_reader_and_metadata() -> None:
    client = _client()
    origin = GcsOrigin(bucket="b", object_name="dir/report.pdf", client=client)

    content = origin.open()
    try:
        assert content.content_type == "image/jpeg"
        assert content.content_length == len(PAYLOAD)
        assert content.filename == "report.pdf"
        assert content.stream.read() == PAYLOAD
    finally:
        content.close()


def test_injected_client_is_not_closed() -> None:
    client = _client()
    origin = GcsOrigin(bucket="b", object_name="k", client=client)

    RemoteDownload.from_(origin).write_to(io.BytesIO())

    client.close.assert_not_called()


def test_object_not_found_maps_to_terminal() -> None:
    client = _client(blob=False)
    # get_blob returning None signals a missing object.
    client.bucket.return_value.get_blob.return_value = None
    origin = GcsOrigin(bucket="b", object_name="missing.bin", client=client)

    with pytest.raises(TerminalDownloadError):
        origin.open()


def test_forbidden_maps_to_terminal() -> None:
    client = _client()
    client.bucket.return_value.get_blob.side_effect = gcs_exceptions.Forbidden("f")
    origin = GcsOrigin(bucket="b", object_name="k", client=client)

    with pytest.raises(TerminalDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_internal_server_error_maps_to_retryable() -> None:
    client = _client()
    client.bucket.return_value.get_blob.side_effect = gcs_exceptions.InternalServerError("e")
    origin = GcsOrigin(bucket="b", object_name="k", client=client)

    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_too_many_requests_maps_to_retryable() -> None:
    client = _client()
    client.bucket.return_value.get_blob.side_effect = gcs_exceptions.TooManyRequests("t")
    origin = GcsOrigin(bucket="b", object_name="k", client=client)

    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_missing_bucket_raises_value_error() -> None:
    with pytest.raises(ValueError):
        GcsOrigin(bucket="", object_name="k")


def test_missing_object_name_raises_value_error() -> None:
    with pytest.raises(ValueError):
        GcsOrigin(bucket="b", object_name="")
