"""Tests for :class:`remote_download.origins.s3.S3Origin` with an injected mock client."""

from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

from remote_download import RemoteDownload
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.s3 import S3Origin

_PAYLOAD = b"the quick brown fox"


def _client(payload: bytes = _PAYLOAD) -> MagicMock:
    client = MagicMock()
    client.get_object.return_value = {
        "Body": io.BytesIO(payload),
        "ContentType": "image/jpeg",
        "ContentLength": len(payload),
    }
    return client


def test_write_to_streams_body_and_resolves_metadata() -> None:
    client = _client()
    origin = S3Origin(bucket="my-bucket", key="tenant/1/photo.jpg", client=client)
    sink = io.BytesIO()

    result = RemoteDownload.from_(origin).write_to(sink)

    client.get_object.assert_called_once_with(Bucket="my-bucket", Key="tenant/1/photo.jpg")
    assert sink.getvalue() == _PAYLOAD
    assert result.content_type == "image/jpeg"
    assert result.content_length == len(_PAYLOAD)
    assert result.filename == "photo.jpg"
    assert result.bytes_transferred == len(_PAYLOAD)


def test_open_uses_streaming_body_directly() -> None:
    client = _client()
    origin = S3Origin(bucket="b", key="dir/sub/file.bin", client=client)

    with origin.open() as content:
        assert content.filename == "file.bin"
        assert content.content_type == "image/jpeg"
        assert content.content_length == len(_PAYLOAD)
        assert content.stream.read() == _PAYLOAD


def test_filename_falls_back_to_full_key_without_slash() -> None:
    client = _client()
    origin = S3Origin(bucket="b", key="report", client=client)

    with origin.open() as content:
        assert content.filename == "report"


def test_injected_client_is_not_closed() -> None:
    client = _client()
    origin = S3Origin(bucket="b", key="k", client=client)

    RemoteDownload.from_(origin).write_to(io.BytesIO())

    client.close.assert_not_called()


def _client_error(code: str, status: int) -> ClientError:
    return ClientError(
        {"Error": {"Code": code, "Message": "m"}, "ResponseMetadata": {"HTTPStatusCode": status}},
        "GetObject",
    )


def test_client_error_4xx_maps_to_terminal() -> None:
    client = MagicMock()
    client.get_object.side_effect = _client_error("AccessDenied", 403)
    origin = S3Origin(bucket="b", key="k", client=client)

    with pytest.raises(TerminalDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_client_error_5xx_maps_to_retryable() -> None:
    client = MagicMock()
    client.get_object.side_effect = _client_error("InternalError", 500)
    origin = S3Origin(bucket="b", key="k", client=client)

    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_botocore_error_maps_to_retryable() -> None:
    client = MagicMock()
    client.get_object.side_effect = EndpointConnectionError(endpoint_url="http://localhost:9000")
    origin = S3Origin(bucket="b", key="k", client=client)

    with pytest.raises(RetryableDownloadError):
        RemoteDownload.from_(origin).write_to(io.BytesIO())


def test_missing_bucket_raises_value_error() -> None:
    with pytest.raises(ValueError):
        S3Origin(bucket="", key="k")


def test_missing_key_raises_value_error() -> None:
    with pytest.raises(ValueError):
        S3Origin(bucket="b", key="   ")
