"""remote-download: stream remote content OUT of any origin through one tiny API.

Read-side twin of ``remote-upload``: pull bytes from an HTTP endpoint, S3 /
MinIO, Azure Blob, GCS, SFTP or FTP and forward them to any sink (an HTTP
response, a file, a pipe) via a single framework-agnostic facade.

    from remote_download import RemoteDownload

    result = (
        RemoteDownload.from_("https://cdn.example.com/report.pdf")
        .checksum("sha256")
        .write_to(out)
    )

The ``HttpOrigin`` and ``FtpOrigin`` backends are pure stdlib and always
available. The cloud / SSH / enterprise-HTTP backends need an extra:

    S3Origin       -> pip install "remote-download[s3]"      (boto3)
    AzureBlobOrigin-> pip install "remote-download[azure]"   (azure-storage-blob)
    GcsOrigin      -> pip install "remote-download[gcs]"     (google-cloud-storage)
    SftpOrigin     -> pip install "remote-download[sftp]"    (paramiko)
    HttpxOrigin    -> pip install "remote-download[httpx]"   (httpx; retries/auth/proxy)

They are importable from the package root lazily (``from remote_download import
S3Origin``) or directly (``from remote_download.origins.s3 import S3Origin``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .content import RemoteContent
from .exceptions import RemoteDownloadError, RetryableDownloadError, TerminalDownloadError
from .facade import RemoteDownload
from .origin import DownloadOrigin
from .origins.ftp import FtpOrigin
from .origins.http import HttpOrigin
from .progress import ProgressListener
from .request import RemoteDownloadRequest
from .result import DownloadResult

__version__ = "0.2.0"

if TYPE_CHECKING:
    from .origins.azure import AzureBlobOrigin
    from .origins.gcs import GcsOrigin
    from .origins.httpx_origin import HttpxOrigin
    from .origins.s3 import S3Origin
    from .origins.sftp import SftpOrigin

# Optional, extra-gated origins: module path + the extra that ships their dep.
_LAZY: dict[str, tuple[str, str]] = {
    "S3Origin": (".origins.s3", "s3"),
    "AzureBlobOrigin": (".origins.azure", "azure"),
    "GcsOrigin": (".origins.gcs", "gcs"),
    "SftpOrigin": (".origins.sftp", "sftp"),
    "HttpxOrigin": (".origins.httpx_origin", "httpx"),
}

__all__ = [
    "RemoteDownload",
    "RemoteDownloadRequest",
    "DownloadOrigin",
    "RemoteContent",
    "DownloadResult",
    "ProgressListener",
    "RemoteDownloadError",
    "RetryableDownloadError",
    "TerminalDownloadError",
    "HttpOrigin",
    "FtpOrigin",
    "S3Origin",
    "AzureBlobOrigin",
    "GcsOrigin",
    "SftpOrigin",
    "HttpxOrigin",
    "__version__",
]


def __getattr__(name: str) -> object:
    """Lazily import the extra-gated origins, with a helpful error if missing."""
    if name in _LAZY:
        import importlib

        module_path, extra = _LAZY[name]
        try:
            module = importlib.import_module(module_path, __name__)
        except ImportError as exc:
            raise ImportError(
                f'{name} requires an optional dependency. Install it with: pip install "remote-download[{extra}]"'
            ) from exc
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
