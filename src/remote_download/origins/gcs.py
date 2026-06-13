""":class:`DownloadOrigin` that reads objects from Google Cloud Storage."""

from __future__ import annotations

import logging
from typing import IO, Any, cast

from google.api_core import exceptions as gcs_exceptions
from google.cloud import storage
from google.oauth2 import service_account

from ..content import RemoteContent
from ..exceptions import RetryableDownloadError, TerminalDownloadError

logger = logging.getLogger(__name__)


def _extract_filename(path: str) -> str:
    """Return the trailing path segment of an object name as the filename."""
    slash = path.rfind("/")
    return path[slash + 1 :] if slash >= 0 else path


class GcsOrigin:
    """:class:`~remote_download.origin.DownloadOrigin` backed by Google Cloud Storage.

    Credentials resolve in this order:

    #. an explicit ``credentials`` object;
    #. a service-account JSON file via ``credentials_path`` (an optional
       ``file:`` prefix is stripped);
    #. Application Default Credentials (env var, ``gcloud``, metadata server).

    For tests / reuse, supply a pre-built ``client`` -- an injected client is
    never closed by this origin (the caller owns its lifecycle).

    Error mapping: a missing object -> :class:`TerminalDownloadError`; ``408`` /
    ``429`` and other API failures -> :class:`RetryableDownloadError`; other
    ``4xx`` codes -> :class:`TerminalDownloadError`.
    """

    def __init__(
        self,
        *,
        bucket: str,
        object_name: str,
        project_id: str | None = None,
        credentials_path: str | None = None,
        credentials: object | None = None,
        client: object | None = None,
    ) -> None:
        if not bucket or not object_name:
            raise ValueError("GcsOrigin: bucket and object_name are required")
        self._bucket = bucket
        self._object_name = object_name
        self._owns_client = client is None
        self._client: Any
        if client is not None:
            self._client = client
        else:
            self._client = self._build_client(project_id, credentials_path, credentials)

    @staticmethod
    def _build_client(
        project_id: str | None,
        credentials_path: str | None,
        credentials: object | None,
    ) -> Any:
        """Resolve credentials and build a :class:`storage.Client`."""
        creds: Any
        if credentials is not None:
            creds = credentials
        elif credentials_path:
            path = credentials_path
            if path.startswith("file:"):
                path = path[len("file:") :]
            creds = service_account.Credentials.from_service_account_file(path)  # type: ignore[no-untyped-call]
        else:
            creds = None
        return storage.Client(project=project_id, credentials=creds)

    def _close_client(self) -> None:
        """Close the owned client, swallowing any teardown failure."""
        try:
            self._client.close()
        except Exception:  # noqa: BLE001 -- best-effort cleanup
            logger.debug("[GcsOrigin] ignored failure closing storage client", exc_info=True)

    def open(self) -> RemoteContent:
        """Open the GCS object and wrap its live reader plus resolved metadata."""
        logger.debug("[GcsOrigin] gs://%s/%s", self._bucket, self._object_name)

        try:
            bucket_ref = self._client.bucket(self._bucket)
            blob = bucket_ref.get_blob(self._object_name)
        except gcs_exceptions.GoogleAPICallError as exc:
            code = exc.code
            if self._owns_client:
                self._close_client()
            msg = f"GCS download gs://{self._bucket}/{self._object_name} failed (code {code})"
            if code in (408, 429):
                raise RetryableDownloadError(msg) from exc
            if code and 400 <= code < 500:
                raise TerminalDownloadError(msg) from exc
            raise RetryableDownloadError(msg) from exc
        except (gcs_exceptions.RetryError, gcs_exceptions.GoogleAPIError) as exc:
            if self._owns_client:
                self._close_client()
            msg = f"GCS download gs://{self._bucket}/{self._object_name} failed"
            raise RetryableDownloadError(msg) from exc

        if blob is None:
            if self._owns_client:
                self._close_client()
            raise TerminalDownloadError(f"GcsOrigin: object not found at gs://{self._bucket}/{self._object_name}")

        reader = blob.open("rb")

        def _on_close() -> None:
            try:
                reader.close()
            except Exception:  # noqa: BLE001 -- best-effort cleanup
                logger.debug("[GcsOrigin] ignored failure closing reader", exc_info=True)
            if self._owns_client:
                self._close_client()

        return RemoteContent(
            stream=cast("IO[bytes]", reader),
            content_type=blob.content_type,
            content_length=blob.size,
            filename=_extract_filename(self._object_name),
            on_close=_on_close,
        )
