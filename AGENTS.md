# AGENTS.md

Guidance for AI coding agents and contributors. `CLAUDE.md` imports this file, and `.github/copilot-instructions.md` adds the review checklist.

## Language

- All deliverables are written in **English**: commit messages, PR/Issue titles and bodies, review comments, code comments and docstrings, and documentation (`README.md`, `AGENTS.md`, etc.).
- Exceptions (keep as is): quotations, technical identifiers, generated files, and external source text.
- Runtime messages (logs, errors) are English.
- Do not rewrite Git history to change the language of past commits.

## Overview

A mitmproxy addon (`mitmproxy-addon/main.py`) that stores every HTTP(S) request/response pair it proxies in MySQL, run with Docker Compose. See `README.md` for setup and usage.

## Commands

```bash
docker compose up -d --build                  # mysql + mitmproxy + phpMyAdmin
docker compose -f compose-db.yaml up -d       # MySQL + phpMyAdmin only
docker compose -f compose-export.yaml up      # dump the live schema to database/schema/ (mysqldef --export)
docker compose -f compose-import.yaml up      # apply database/schema/*.sql to the DB (joins the project's default network, so the database must be running)
python -m pip install -r mitmproxy-addon/requirements-dev.txt && python -m pytest mitmproxy-addon   # run the addon tests (no database or network needed)
```

There is no linter or build script. The `Test` workflow (`.github/workflows/test.yml`) runs the pytest suite through the reusable Python CI workflow from `book000/templates` (ruff jobs disabled) on pull requests and pushes to `main`/`master`. CI (`.github/workflows/docker.yml`) runs an unprivileged smoke test against the explicit PR head revision for PRs targeting `main` or `master`. The smoke test starts `docker compose up` and fails if the `mitmproxy` container is not running or has restarted. The `Docker CI / Check finished Docker CI` job builds the PR head image locally for `linux/amd64` and `linux/arm64` with `contents: read` and no registry push. Pushes to `main` or `master` run the same smoke test against the pushed revision, then build and release that verified revision with the reusable workflow from `book000/templates`.

## Structure

- `mitmproxy-addon/`: `main.py` (`Database` and `Addon` classes), `entrypoint.sh` (runs `mitmdump -s /app/main.py --set confdir=/data/mitmproxy-conf/`), `Dockerfile`, `requirements.txt`. Connection settings come from `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` and optional `DB_PORT`.
- `mitmproxy-addon/tests/`: pytest tests for `main.py`; they use in-memory fake databases because the SQL is MySQL-specific and use `asyncio.run`, so keep them free of network, database, clock and time-zone dependence; `requirements-dev.txt` adds pytest to `requirements.txt`.
- `database/`: `schema/mitm-packet-sniffer.sql` (source of truth for the schema; also mounted into the MySQL init directory by `compose.yaml`) and a `mysqldef` (sqldef) wrapper image used by the export/import compose files.
- `compose*.yaml`: see Commands.

## Conventions

- Database access is asynchronous (`aiomysql`); pass values to SQL as parameters (`%s` placeholders), never by string concatenation.
- Binary bodies are stored as Base64; the content type is classified as `BINARY` / `JSON` / `XML` / `TEXT` (or `NULL` when there is no content). Keep this consistent with the `*_content_type` columns when changing the classification.
- Intercepted traffic can contain personal data and credentials: never log bodies or headers, and never commit anything from `data/` (mitmproxy CA certificate and key, git-ignored) or `mysql/`.
- Deliberate choices, not defects: the DB credentials in `compose*.yaml` are development defaults; `entrypoint.sh` does not set `tls_version_client_min` because explicitly setting it crashes mitmproxy at startup with some OpenSSL builds; the 30 second sleep after an abnormal `mitmdump` exit throttles restarts caused by `restart: always`.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/); branches follow [Conventional Branch](https://conventional-branch.github.io) short form (`feat/...`, `fix/...`).
- Do not commit to Renovate PRs. Never commit secrets.
