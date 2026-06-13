"""A :class:`~remote_download.origin.DownloadOrigin` backed by Amazon S3 (boto3)."""

from __future__ import annotations

import logging
from typing import IO, Any, cast

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from ..content import RemoteContent
from ..exceptions import RetryableDownloadError, TerminalDownloadError

logger = logging.getLogger(__name__)


def _extract_filename(path: str) -> str:
    """Return the trailing path segment (characters after the last ``/``)."""
    slash = path.rfind("/")
    return path[slash + 1 :] if slash >= 0 else path


class S3Origin:
    """Reads a single object from Amazon S3 (or any S3-compatible service).

    Works against AWS S3 and S3-compatible backends (MinIO, Ceph, LocalStack,
    the GCS XML API) via the boto3 ``get_object`` call.

    Credentials resolve as follows:

    * static ``access_key`` / ``secret_key`` when both are supplied;
    * otherwise the default boto3 credential chain (env vars,
      ``~/.aws/credentials``, instance / container IAM roles).

    Set ``endpoint`` for S3-compatible services. Path-style addressing is then
    enabled automatically (virtual-host ``bucket.localhost`` resolution fails
    against most such services); override with ``path_style`` if needed.

    **Client lifecycle:** by default a fresh client is built per download and
    closed when the returned :class:`RemoteContent` is closed. Inject a shared
    ``client`` for high throughput -- this origin then reuses it and never
    closes it (the caller owns its lifecycle).

    Status mapping: a ``ClientError`` with a ``4xx`` status ->
    :class:`~remote_download.exceptions.TerminalDownloadError`; a ``5xx`` status
    or any ``BotoCoreError`` (connection, DNS, timeout) ->
    :class:`~remote_download.exceptions.RetryableDownloadError`.
    """

    def __init__(
        self,
        *,
        bucket: str,
        key: str,
        region: str = "us-east-1",
        endpoint: str | None = None,
        path_style: bool | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
        client: object | None = None,
    ) -> None:
        if not bucket or not bucket.strip():
            raise ValueError("S3Origin: bucket is required")
        if not key or not key.strip():
            raise ValueError("S3Origin: key is required")
        self._bucket = bucket
        self._key = key
        self._region = region
        self._endpoint = endpoint
        self._path_style = path_style if path_style is not None else (endpoint is not None)
        self._access_key = access_key
        self._secret_key = secret_key
        self._client = client

    def open(self) -> RemoteContent:
        """Issue the GET, validate the status, and wrap the live body."""
        logger.debug("[S3Origin] GET s3://%s/%s endpoint=%s", self._bucket, self._key, self._endpoint)

        owns_client = self._client is None
        s3: Any = self._client if self._client is not None else self._build_client()
        try:
            resp = s3.get_object(Bucket=self._bucket, Key=self._key)
        except ClientError as exc:
            if owns_client and hasattr(s3, "close"):
                s3.close()
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            msg = f"S3 GET {self._bucket}/{self._key} failed (HTTP {status})"
            if status and 400 <= status < 500:
                raise TerminalDownloadError(msg) from exc
            raise RetryableDownloadError(msg) from exc
        except BotoCoreError as exc:
            # Network / SDK-side failure (connection, DNS, timeout) -- worth retrying.
            if owns_client and hasattr(s3, "close"):
                s3.close()
            raise RetryableDownloadError(f"S3 GET {self._bucket}/{self._key} network failure") from exc

        body = resp["Body"]

        def _on_close() -> None:
            # botocore's StreamingBody is also closed by RemoteContent.close(); closing
            # it twice is harmless, but the client teardown must be best-effort.
            try:
                body.close()
            except Exception:  # noqa: BLE001 -- best-effort cleanup
                logger.debug("[S3Origin] ignored body close failure", exc_info=True)
            if owns_client and hasattr(s3, "close"):
                try:
                    s3.close()
                except Exception:  # noqa: BLE001 -- best-effort cleanup
                    logger.debug("[S3Origin] ignored client close failure", exc_info=True)

        # The body is a botocore StreamingBody, which already supports read(size)
        # and close(), so it is usable directly with no adapter.
        return RemoteContent(
            stream=cast("IO[bytes]", body),
            content_type=resp.get("ContentType"),
            content_length=resp.get("ContentLength"),
            filename=_extract_filename(self._key),
            on_close=_on_close,
        )

    def _build_client(self) -> Any:
        kwargs: dict[str, Any] = {"region_name": self._region, "endpoint_url": self._endpoint}
        if self._access_key and self._secret_key:
            kwargs["aws_access_key_id"] = self._access_key
            kwargs["aws_secret_access_key"] = self._secret_key
        if self._path_style:
            kwargs["config"] = Config(s3={"addressing_style": "path"})
        return boto3.client("s3", **kwargs)
