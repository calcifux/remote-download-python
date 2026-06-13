"""Tests for :class:`AzureBlobOrigin` with an injected mock ``BlobClient``.

The Azure SDK is never contacted: a :class:`~unittest.mock.MagicMock` stands in
for the ``BlobClient`` so ``download_blob`` returns a fake downloader whose
``read`` is backed by an in-memory buffer and whose ``properties`` carry the
metadata. Error mapping: a 4xx ``HttpResponseError`` -> terminal, a 5xx (or
transport ``ServiceRequestError``) -> retryable.
"""

from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest
from azure.core.exceptions import HttpResponseError, ServiceRequestError
from azure.storage.blob import BlobClient

from remote_download import RemoteDownload
from remote_download.exceptions import RetryableDownloadError, TerminalDownloadError
from remote_download.origins.azure import AzureBlobOrigin

_PAYLOAD = b"the quick brown fox jumps over the lazy dog"


def _client(
    data: bytes = _PAYLOAD,
    *,
    content_type: str | None = "image/jpeg",
) -> MagicMock:
    client = MagicMock(spec=BlobClient)
    downloader = MagicMock()
    downloader.read.side_effect = io.BytesIO(data).read
    downloader.properties.content_settings.content_type = content_type
    downloader.properties.size = len(data)
    client.download_blob.return_value = downloader
    return client


def test_success_streams_bytes_and_metadata() -> None:
    client = _client()
    origin = AzureBlobOrigin(container="c", blob="contracts/2026/abc.jpg", client=client)
    sink = io.BytesIO()

    result = RemoteDownload.from_(origin).write_to(sink)

    assert sink.getvalue() == _PAYLOAD
    assert result.content_type == "image/jpeg"
    assert result.content_length == len(_PAYLOAD)
    assert result.filename == "abc.jpg"
    assert result.bytes_transferred == len(_PAYLOAD)
    client.download_blob.assert_called_once()


def test_open_returns_resolved_content() -> None:
    client = _client()
    origin = AzureBlobOrigin(container="c", blob="b", client=client)

    with origin.open() as content:
        assert content.content_type == "image/jpeg"
        assert content.content_length == len(_PAYLOAD)
        assert content.filename == "b"
        assert content.stream.read() == _PAYLOAD


def test_filename_without_slash_is_whole_blob() -> None:
    client = _client()
    origin = AzureBlobOrigin(container="c", blob="report.pdf", client=client)

    with origin.open() as content:
        assert content.filename == "report.pdf"


def test_injected_client_not_closed() -> None:
    client = _client()
    origin = AzureBlobOrigin(container="c", blob="b", client=client)

    RemoteDownload.from_(origin).write_to(io.BytesIO())

    client.close.assert_not_called()


def test_missing_content_settings_yields_none_type() -> None:
    client = _client()
    client.download_blob.return_value.properties.content_settings = None
    origin = AzureBlobOrigin(container="c", blob="b", client=client)

    with origin.open() as content:
        assert content.content_type is None


def test_http_403_maps_to_terminal() -> None:
    client = _client()
    exc = HttpResponseError()
    exc.status_code = 403
    client.download_blob.side_effect = exc
    origin = AzureBlobOrigin(container="c", blob="b", client=client)

    with pytest.raises(TerminalDownloadError):
        origin.open()


def test_http_500_maps_to_retryable() -> None:
    client = _client()
    exc = HttpResponseError()
    exc.status_code = 500
    client.download_blob.side_effect = exc
    origin = AzureBlobOrigin(container="c", blob="b", client=client)

    with pytest.raises(RetryableDownloadError):
        origin.open()


def test_service_request_error_maps_to_retryable() -> None:
    client = _client()
    client.download_blob.side_effect = ServiceRequestError("x")
    origin = AzureBlobOrigin(container="c", blob="b", client=client)

    with pytest.raises(RetryableDownloadError):
        origin.open()


def test_missing_container_raises_value_error() -> None:
    with pytest.raises(ValueError):
        AzureBlobOrigin(container="", blob="b", client=_client())


def test_missing_blob_raises_value_error() -> None:
    with pytest.raises(ValueError):
        AzureBlobOrigin(container="c", blob="", client=_client())


def test_no_auth_source_raises_value_error() -> None:
    with pytest.raises(ValueError):
        AzureBlobOrigin(container="c", blob="b")
