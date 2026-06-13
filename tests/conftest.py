"""Pytest config: skip backend tests whose optional SDK is not installed.

Lets the suite run with only the base install (plain ``uv sync`` / ``uv run
pytest``): the core tests pass and the optional-backend test modules are skipped
instead of erroring at import. For the full suite, install the extras:

    uv run --all-extras pytest
"""

from __future__ import annotations

import importlib.util

# Optional-backend test module -> the third-party import it needs.
_OPTIONAL_BACKENDS = {
    "test_s3_origin.py": "boto3",
    "test_azure_origin.py": "azure.storage.blob",
    "test_gcs_origin.py": "google.cloud.storage",
    "test_sftp_origin.py": "paramiko",
    "test_httpx_origin.py": "httpx",
    "test_integration_fastapi.py": "fastapi",
    "test_integration_flask.py": "flask",
    "test_integration_django.py": "django",
}


def _is_missing(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is None
    except ModuleNotFoundError:
        # A parent package is absent (e.g. no `azure` at all).
        return True


collect_ignore = [name for name, module in _OPTIONAL_BACKENDS.items() if _is_missing(module)]
