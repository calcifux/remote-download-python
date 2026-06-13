# Contributing to remote-download

Thanks for your interest in contributing! This document explains how to get the
project running locally, the conventions we follow, and how to send a Pull
Request with the best odds of being merged.

## Quick start

```bash
git clone https://github.com/calcifux/remote-download-python.git
cd remote-download-python
uv sync --all-extras            # venv + all backend SDKs + dev tools
uv run pytest                   # if the suite is green, you're ready
```

> Without all extras (`uv sync`), the backend tests that need a missing SDK are
> **skipped** rather than failing — the core suite still runs. For the full
> suite, use `--all-extras` (or `uv run --all-extras pytest`).

If you don't use `uv`: create a venv and `pip install -e ".[all]"` plus
`pytest ruff mypy`.

## Requirements

- **Python 3.14+**
- **[uv](https://docs.astral.sh/uv/)** (recommended) for env + dependency management
- **Git** with SSH or HTTPS auth to GitHub

No live cloud services are needed: the backend tests use injected mock clients /
fake connectors / local servers, never real network calls.

## Repository layout

```
src/remote_download/
  __init__.py        public API (re-exports + lazy extra-gated origins)
  facade.py          RemoteDownload.from_(...)
  request.py         fluent RemoteDownloadRequest (write_to / write_to_file / fetch / as_stream)
  origin.py          DownloadOrigin protocol (the port)
  content.py         RemoteContent (live stream + metadata + cleanup hook)
  result.py          DownloadResult
  stream.py          metered copy loop (byte count + progress + checksum)
  exceptions.py      RemoteDownloadError / RetryableDownloadError / TerminalDownloadError
  origins/           one module per backend (http, ftp, s3, azure, gcs, sftp, httpx_origin)
tests/               pytest; offline (mock clients / fake connectors / local servers)
```

## Guardrails (what CI validates)

Before opening a PR, run everything and leave it green:

```bash
uv run ruff format .        # format        | --check verifies only (CI mode)
uv run ruff check .         # lint          | --fix auto-fixes
uv run mypy                 # types (strict)
uv run --all-extras pytest  # tests
uv build                    # sdist + wheel build sanity
```

All at once:

```bash
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run --all-extras pytest
```

## Code style

- Identifiers, comments and docstrings in **English**.
- Every module starts with `from __future__ import annotations` (Ruff enforces it).
- Full type hints: `mypy` runs in **strict** mode over `src/remote_download`.
- Use `X | None`, not `Optional[X]`.
- Formatting and import order are handled by **Ruff** — don't format by hand.
- No emojis in code/comments/docstrings.

## Adding a new backend origin

1. Add `src/remote_download/origins/<name>.py` with a class implementing
   `def open(self) -> RemoteContent`. Return a live binary stream plus the
   metadata you can resolve (content type / length / filename). Release provider
   resources (SDK client, session) through the `RemoteContent` `on_close` hook —
   and close only a client you created yourself; an injected `client=` belongs
   to the caller.
2. Map provider failures to the two exceptions: transient (network, 5xx,
   timeout) → `RetryableDownloadError`; permanent (auth, 4xx, not-found,
   validation) → `TerminalDownloadError`. Always chain with `from exc`.
3. If it needs a third-party SDK, add an extra in `pyproject.toml`
   (`[project.optional-dependencies]`), wire it into `all`, register the class
   in the lazy `_LAZY` map, `__all__`, and the `TYPE_CHECKING` block in
   `__init__.py`, and import the SDK at module top. Stdlib-only origins (HTTP,
   FTP) are imported eagerly and need no extra.
4. Add offline tests (inject a mock client / a fake connector seam / a local
   server, like the existing backends) and document it in the README.

## Branches and commits

- `main` is always green. Don't push directly; open a PR.
- Feature branches: `feat/azure-sas`, `fix/http-redirect-mapping`, `docs/readme-examples`.
- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`,
  `docs:`, `refactor:`, `test:`, `ci:`, `chore:`.

## PR checklist

- [ ] `ruff format --check .` and `ruff check .` pass
- [ ] `mypy` passes (strict)
- [ ] `uv run --all-extras pytest` passes
- [ ] `uv build` succeeds
- [ ] Subject follows Conventional Commits
- [ ] No secrets, credentials, or personal data
- [ ] Public behavior changes are reflected in the README / CHANGELOG

## Code of Conduct

This project adopts the [Code of Conduct](CODE_OF_CONDUCT.md) (Contributor
Covenant 2.1). By participating, you agree to abide by it.

## License

By contributing, you agree that your contribution is licensed under the
[MIT License](LICENSE).
