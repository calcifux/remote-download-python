# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-06-13

### Added

- Optional web-framework adapters under `remote_download.integrations`:
  `fastapi`, `flask`, and `django` modules with `attachment(origin, filename=None)`
  and `inline(...)` that stream an origin straight to an HTTP response (chunked,
  resources released on completion, errors mapped to 404 / 502). Gated behind the
  `[fastapi]` / `[flask]` / `[django]` extras and powered by a framework-neutral
  `integrations._base.prepare`.

## [0.1.0] - 2026-06-13

Initial Python port of the Java remote-download library.

### Added

- Core facade `RemoteDownload` with fluent `RemoteDownloadRequest` builder and
  three ways to consume content: `write_to`, `write_to_file`, `fetch`,
  `as_stream`.
- `DownloadOrigin` port plus `RemoteContent`, `DownloadResult`, and
  `ProgressListener`.
- Writer-driven metered copy that reports byte count, progress, and an optional
  checksum, flushing per chunk for incremental forwarding.
- Error hierarchy split into `RetryableDownloadError` and `TerminalDownloadError`.
- `HttpOrigin` (stdlib, redirects followed) and `FtpOrigin` (stdlib, FTP / FTPS)
  backends, always available.
- Optional backends: `S3Origin` (`[s3]`), `AzureBlobOrigin` (`[azure]`),
  `GcsOrigin` (`[gcs]`), `SftpOrigin` (`[sftp]`), and `HttpxOrigin` (`[httpx]`).
- `py.typed` marker (typed package).
- Requires Python >= 3.14.
