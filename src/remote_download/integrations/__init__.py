"""Thin, optional web-framework adapters that stream an origin to an HTTP response.

Each framework lives in its own module behind its own extra, so importing one
without the framework installed fails clearly:

    from remote_download.integrations.fastapi import attachment  # remote-download[fastapi]
    from remote_download.integrations.flask import attachment    # remote-download[flask]
    from remote_download.integrations.django import attachment   # remote-download[django]

They are tiny wrappers over the framework-neutral :func:`._base.prepare`, which
opens the origin and yields the body in chunks (releasing every resource when
the stream is exhausted). Frameworks not covered here (plain WSGI/ASGI, CLI,
task queues) need no adapter -- use the core ``write_to`` / ``as_stream`` API.
"""

from __future__ import annotations
