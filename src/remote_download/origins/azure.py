"""Download origin that reads blobs from Azure Blob Storage."""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from typing import IO, cast

from azure.core.exceptions import AzureError, HttpResponseError, ServiceRequestError
from azure.storage.blob import BlobClient

from ..content import RemoteContent
from ..exceptions import RetryableDownloadError, TerminalDownloadError

logger = logging.getLogger(__name__)


def _extract_filename(path: str) -> str:
    """Return the trailing path segment of a blob name (after the last ``/``)."""
    slash = path.rfind("/")
    return path[slash + 1 :] if slash >= 0 else path


class AzureBlobOrigin:
    """:class:`~remote_download.origin.DownloadOrigin` for Azure Blob Storage.

    Authenticates one of three ways: a full connection string, an endpoint URL
    plus an optional SAS token, or a pre-built :class:`BlobClient` (handy for
    reuse and tests). Downloads stream the blob body lazily through the SDK.

    Status mapping: a 4xx :class:`HttpResponseError` ->
    :class:`~remote_download.exceptions.TerminalDownloadError`; a 5xx response,
    a transport :class:`ServiceRequestError`, or any other
    :class:`AzureError` -> :class:`~remote_download.exceptions.RetryableDownloadError`.
    """

    def __init__(
        self,
        *,
        container: str,
        blob: str,
        connection_string: str | None = None,
        endpoint: str | None = None,
        sas_token: str | None = None,
        client: BlobClient | None = None,
    ) -> None:
        if not container:
            raise ValueError("AzureBlobOrigin: container is required")
        if not blob:
            raise ValueError("AzureBlobOrigin: blob is required")
        if client is None and not connection_string and not endpoint:
            raise ValueError("AzureBlobOrigin: either connection_string, endpoint, or a client must be provided")
        self._container = container
        self._blob = blob
        self._connection_string = connection_string
        self._endpoint = endpoint
        self._sas_token = sas_token
        self._client = client

    def _build_client(self) -> BlobClient:
        """Build a :class:`BlobClient` from the configured connection string / endpoint."""
        if self._connection_string:
            return BlobClient.from_connection_string(
                self._connection_string,
                container_name=self._container,
                blob_name=self._blob,
            )
        # __init__ guarantees endpoint is set when no connection string is given.
        assert self._endpoint is not None
        return BlobClient(
            account_url=self._endpoint,
            container_name=self._container,
            blob_name=self._blob,
            credential=self._sas_token,
        )

    def open(self) -> RemoteContent:
        """Open the blob, resolve its metadata, and wrap the live body stream."""
        logger.debug("[AzureBlobOrigin] %s/%s", self._container, self._blob)

        owns_client = self._client is None
        client = self._client or self._build_client()

        try:
            downloader = client.download_blob()
            props = downloader.properties
            content_type = props.content_settings.content_type if props.content_settings else None
            return RemoteContent(
                # _BlobStream is an io.RawIOBase, which is not nominally IO[bytes].
                stream=cast("IO[bytes]", _BlobStream(downloader)),
                content_type=content_type,
                content_length=props.size,
                filename=_extract_filename(self._blob),
                on_close=self._make_on_close(client) if owns_client else None,
            )
        except HttpResponseError as exc:
            status = exc.status_code
            if owns_client:
                client.close()
            msg = f"Azure download {self._container}/{self._blob} failed (HTTP {status})"
            if status is not None and 400 <= status < 500:
                raise TerminalDownloadError(msg) from exc
            raise RetryableDownloadError(msg) from exc
        except (ServiceRequestError, AzureError) as exc:
            if owns_client:
                client.close()
            raise RetryableDownloadError(f"Azure download {self._container}/{self._blob} failed") from exc

    @staticmethod
    def _make_on_close(client: BlobClient) -> Callable[[], None]:
        """Return a best-effort hook that closes a client this origin owns."""

        def _on_close() -> None:
            try:
                client.close()
            except Exception:  # noqa: BLE001 -- best-effort cleanup
                logger.debug("[AzureBlobOrigin] ignored client close failure", exc_info=True)

        return _on_close


class _BlobStream(io.RawIOBase):
    """Read-only stream adapter over Azure's ``StorageStreamDownloader``.

    The downloader exposes ``read(size)`` but no ``close()`` and is not an
    :class:`io.RawIOBase`, so wrap it to satisfy the copy loop's stream
    contract (``read(size)`` / ``close()``).
    """

    def __init__(self, downloader: object) -> None:
        super().__init__()
        self._downloader = downloader

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray | memoryview) -> int:  # type: ignore[override]
        view = memoryview(b)
        chunk = self._downloader.read(len(view))  # type: ignore[attr-defined]
        if not chunk:
            return 0
        n = len(chunk)
        view[:n] = chunk
        return n
