"""Django adapter: stream a download origin to the client.

Requires the ``[django]`` extra. Use inside a view::

    from remote_download import S3Origin
    from remote_download.integrations.django import attachment

    def download(request, key):
        return attachment(S3Origin(bucket="b", key=key), filename=key.rsplit("/", 1)[-1])
"""

from __future__ import annotations

from django.http import Http404, HttpResponse, StreamingHttpResponse

from ..exceptions import RetryableDownloadError, TerminalDownloadError
from ..origin import DownloadOrigin
from ._base import prepare


def _serve(origin: DownloadOrigin, disposition: str, filename: str | None) -> HttpResponse | StreamingHttpResponse:
    try:
        streamed = prepare(origin, disposition=disposition, filename=filename)
    except TerminalDownloadError as exc:
        raise Http404(str(exc)) from exc
    except RetryableDownloadError:
        return HttpResponse(status=502)
    response = StreamingHttpResponse(streamed.chunks, content_type=streamed.media_type)
    for key, value in streamed.headers.items():
        response[key] = value
    return response


def attachment(origin: DownloadOrigin, filename: str | None = None) -> HttpResponse | StreamingHttpResponse:
    """Stream ``origin`` to the client as a download (``Content-Disposition: attachment``)."""
    return _serve(origin, "attachment", filename)


def inline(origin: DownloadOrigin, filename: str | None = None) -> HttpResponse | StreamingHttpResponse:
    """Stream ``origin`` to the client for inline display (``Content-Disposition: inline``)."""
    return _serve(origin, "inline", filename)
