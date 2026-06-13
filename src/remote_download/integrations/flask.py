"""Flask adapter: stream a download origin to the client.

Requires the ``[flask]`` extra. Use inside a view::

    from remote_download import S3Origin
    from remote_download.integrations.flask import attachment

    @app.get("/files/<path:key>")
    def download(key):
        return attachment(S3Origin(bucket="b", key=key), filename=key.rsplit("/", 1)[-1])
"""

from __future__ import annotations

from flask import Response, abort

from ..exceptions import RetryableDownloadError, TerminalDownloadError
from ..origin import DownloadOrigin
from ._base import prepare


def _serve(origin: DownloadOrigin, disposition: str, filename: str | None) -> Response:
    try:
        streamed = prepare(origin, disposition=disposition, filename=filename)
    except TerminalDownloadError:
        abort(404)
    except RetryableDownloadError:
        abort(502)
    return Response(streamed.chunks, mimetype=streamed.media_type, headers=streamed.headers)


def attachment(origin: DownloadOrigin, filename: str | None = None) -> Response:
    """Stream ``origin`` to the client as a download (``Content-Disposition: attachment``)."""
    return _serve(origin, "attachment", filename)


def inline(origin: DownloadOrigin, filename: str | None = None) -> Response:
    """Stream ``origin`` to the client for inline display (``Content-Disposition: inline``)."""
    return _serve(origin, "inline", filename)
