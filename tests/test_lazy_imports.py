"""Lazy package-root import behaviour (stdlib origins always present, extras lazy)."""

from __future__ import annotations

import pytest


def test_extra_gated_origins_import_from_root() -> None:
    # Needs every backend SDK; skip cleanly when the extras are not installed.
    for module in ("boto3", "azure.storage.blob", "google.cloud.storage", "paramiko", "httpx"):
        pytest.importorskip(module)
    from remote_download import (  # noqa: F401
        AzureBlobOrigin,
        GcsOrigin,
        HttpxOrigin,
        S3Origin,
        SftpOrigin,
    )


def test_stdlib_origins_are_always_available() -> None:
    import remote_download

    assert remote_download.HttpOrigin is not None
    assert remote_download.FtpOrigin is not None
    assert "HttpOrigin" in remote_download.__all__
    assert "FtpOrigin" in remote_download.__all__


def test_unknown_attribute_raises_attribute_error() -> None:
    import remote_download

    with pytest.raises(AttributeError):
        remote_download.Nope  # noqa: B018


def test_version_is_non_empty_str() -> None:
    import remote_download

    assert isinstance(remote_download.__version__, str)
    assert remote_download.__version__
