"""Public, framework-agnostic entry point of the library."""

from __future__ import annotations

from .origin import DownloadOrigin
from .request import RemoteDownloadRequest
from .stream import DEFAULT_CHUNK_SIZE


class RemoteDownload:
    """Entry point: start a fluent download request.

    ::

        # 1. Public URL (plain HTTP GET, redirects followed)
        RemoteDownload.from_("https://cdn.example.com/file.pdf").write_to(out)

        # 2. Pre-built origin with auth, cloud storage, SFTP, ...
        origin = S3Origin(bucket="my-bucket", key="tenant/123/photo.jpg",
                          endpoint="http://localhost:9000",
                          access_key=ak, secret_key=sk)
        result = RemoteDownload.from_(origin).checksum("sha256").write_to(out)

        # 3. Inspect metadata before consuming the body
        with RemoteDownload.from_(origin).fetch() as content:
            print(content.content_type, content.content_length)
            content.stream.read()
    """

    #: Default chunk size used by the copy loop when none is supplied (8 KiB).
    DEFAULT_CHUNK_SIZE = DEFAULT_CHUNK_SIZE

    @staticmethod
    def from_(source: DownloadOrigin | str) -> RemoteDownloadRequest:
        """Start a request against an origin, or a URL for a plain HTTP GET.

        A ``str`` is treated as an absolute HTTP/HTTPS URL and wrapped in a
        default :class:`~remote_download.origins.http.HttpOrigin` (GET, no auth,
        redirects followed). Any other object is used directly as the
        :class:`~remote_download.origin.DownloadOrigin`.
        """
        if isinstance(source, str):
            from .origins.http import HttpOrigin

            return RemoteDownloadRequest(HttpOrigin(source))
        return RemoteDownloadRequest(source)
