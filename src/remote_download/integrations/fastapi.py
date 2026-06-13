"""FastAPI / Starlette adapter: stream a download origin to the client.

Requires the ``[fastapi]`` extra. Use inside a path operation::

    from remote_download import S3Origin
    from remote_download.integrations.fastapi import attachment

    @app.get("/files/{key:path}")
    def download(key: str):
        return attachment(S3Origin(bucket="b", key=key), filename=key.rsplit("/", 1)[-1])

Use a synchronous ``def`` path operation so the blocking transfer runs in the
threadpool instead of the event loop.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from ..exceptions import RetryableDownloadError, TerminalDownloadError
from ..origin import DownloadOrigin
from ._base import prepare


def _serve(origin: DownloadOrigin, disposition: str, filename: str | None) -> StreamingResponse:
    try:
        streamed = prepare(origin, disposition=disposition, filename=filename)
    except TerminalDownloadError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RetryableDownloadError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return StreamingResponse(streamed.chunks, media_type=streamed.media_type, headers=streamed.headers)


def attachment(origin: DownloadOrigin, filename: str | None = None) -> StreamingResponse:
    """Stream ``origin`` to the client as a download (``Content-Disposition: attachment``)."""
    return _serve(origin, "attachment", filename)


def inline(origin: DownloadOrigin, filename: str | None = None) -> StreamingResponse:
    """Stream ``origin`` to the client for inline display (``Content-Disposition: inline``)."""
    return _serve(origin, "inline", filename)
