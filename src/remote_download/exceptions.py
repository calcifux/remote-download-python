"""Exception hierarchy for remote-download.

Origins translate provider failures into one of two subtypes so callers can act
on the distinction without parsing messages:

* :class:`RetryableDownloadError` -- transient (network blip, 5xx, timeout):
  retrying later may succeed.
* :class:`TerminalDownloadError` -- permanent (auth, 4xx, not-found, validation):
  retrying the same request will fail again; fix something first.

This retryable/terminal split is the deliberate improvement over a single
exception type: it lets a fetch / sync coordinator decide between "keep
retrying" and "mark failed, surface to user".
"""

from __future__ import annotations


class RemoteDownloadError(Exception):
    """Base error for failures raised while opening or streaming a remote resource.

    Prefer raising one of the two subtypes (:class:`RetryableDownloadError` /
    :class:`TerminalDownloadError`) so callers can branch on retry semantics.
    """


class RetryableDownloadError(RemoteDownloadError):
    """A transient download failure -- a network blip, a 5xx response, a timeout.

    Callers with a retry budget (a fetch queue, a sync coordinator) should
    re-enqueue with backoff when they catch this.
    """


class TerminalDownloadError(RemoteDownloadError):
    """A permanent download failure -- invalid credentials, a 4xx, missing object.

    Retrying the same request will fail again; the caller must change something
    (re-auth, fix the URL / key, escalate) instead of blindly retrying.
    """
