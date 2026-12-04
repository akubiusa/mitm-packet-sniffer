# mitm-packet-sniffer

A [mitmproxy](https://mitmproxy.org/) addon that records every HTTP(S) request/response pair passing through the proxy into a MySQL database. It runs as a Docker Compose stack of MySQL, mitmproxy (with the addon) and phpMyAdmin.

Only use it to inspect traffic you are entitled to inspect. Stored requests and responses contain whatever the clients sent, including credentials and personal data.

## Setup

Requirements: Docker with the Compose plugin.

```bash
docker compose up -d --build
```

This starts:

| Service | Description | Host port |
|---|---|---|
| `mysql` | MySQL. The schema in `database/schema/` is loaded on first start. Data is kept in `./mysql`. | none |
| `mitmproxy` | `mitmdump` with `mitmproxy-addon/main.py`. State (including the CA certificate) is kept in `./data`. | `10000` (proxy, `8080` in the container) |
| `phpmyadmin` | Web UI for the database, pre-configured to log in as the application user. | `127.0.0.1:8080` |

phpMyAdmin is bound to the Docker host's loopback interface by default in both Compose configurations. For remote administration, require explicit authentication or use an authenticated access layer before exposing it; changing the development password alone does not protect the automatic login.

The database credentials in `compose.yaml` (`mitm-packet-sniffer` / `mitm-packet-sniffer-password`, root password `rootPassword`) are development defaults. Change them before exposing the stack to anything untrusted.

### Intercepting HTTPS

1. Start the stack once so mitmproxy generates its CA in `./data/mitmproxy-conf/` (for example `mitmproxy-ca-cert.pem`).
2. Install and trust that certificate on the client device.
3. Point the client's HTTP/HTTPS proxy at `<docker-host>:10000`.

Keep `./data/mitmproxy-conf/` private: it holds the CA private key. The directory is git-ignored.

## Usage

Once a client uses the proxy, each response is stored as one row in the `responses` table. Browse it in phpMyAdmin at <http://localhost:8080/> or query it with any MySQL client.

### What is stored

`responses` has one row per HTTP response, with the request side (`host`, `port`, `method`, `scheme`, `authority`, `path`, `query`, `request_headers`, `request_content`, `http_version`) and the response side (`status_code`, `response_headers`, `response_content`), plus `created_at`. Details:

- `path` has the query string removed; `path_hash` is the MD5 of `path`. `query`, `request_headers`, and `response_headers` are JSON arrays of `[name, value]` pairs in their original order, preserving repeated names (for example, `[["a", "1"], ["a", "2"]]`). Empty collections are represented by `[]`. Rows recorded before this change contain JSON objects instead.
- `request_content` / `response_content` are the decoded bodies. `*_content_type` classifies each body as `BINARY` (not valid UTF-8, stored Base64-encoded), `JSON`, `XML`, `TEXT`, or `NULL` (no content available). If Content-Encoding decoding fails, the raw body is stored Base64-encoded with type `DECODE_ERR`; the original headers retain the encoding information.
- Database writes apply backpressure to proxy hooks. At shutdown, pending writes have 5 seconds to finish before they are cancelled and the database pool is closed; failed or cancelled writes are logged without traffic contents.

### Host ignore list

To avoid decrypting the same TLS hosts over and over, the addon keeps an `ignore_hosts` table (`address`, `created_at`, `last_seen_at`, `next_check_phase`) keyed by SNI (or the server address when there is no SNI):

- When a client completes a TLS handshake with mitmproxy, the host is inserted into `ignore_hosts`, or, if already present, its `last_seen_at` is refreshed and `next_check_phase` is incremented.
- On the next connection to a listed host, the TLS connection is passed through untouched (and therefore not recorded) until the interval for its phase has elapsed since `last_seen_at`: phase 1 is 1 minute, then 5 minutes, 30 minutes, 1 hour, 3 hours, 6 hours, 12 hours, 24 hours, and phase 9 is 48 hours. Beyond phase 9 the host is ignored indefinitely.
- When a client's TLS handshake with mitmproxy fails (for example because it does not trust the CA), the host is removed from `ignore_hosts`.
- Plain HTTP traffic is always recorded.

To make a host intercepted again, delete its row from `ignore_hosts`.

### Configuration

The addon reads these environment variables (set in `compose.yaml`):

| Variable | Required | Description |
|---|---|---|
| `DB_HOST` | yes | MySQL host |
| `DB_PORT` | no | MySQL port (default `3306`) |
| `DB_USER` | yes | MySQL user |
| `DB_PASSWORD` | yes | MySQL password |
| `DB_NAME` | yes | Database name |

### Database only

`docker compose -f compose-db.yaml up -d` starts only MySQL (without the schema auto-load) and phpMyAdmin.

### Schema export and import

The schema is managed with [sqldef](https://github.com/sqldef/sqldef) (`mysqldef`) through the image in `database/`:

```bash
# Dump the live schema to database/schema/mitm-packet-sniffer.sql
docker compose -f compose-export.yaml up

# Apply database/schema/mitm-packet-sniffer.sql to the database
docker compose -f compose-import.yaml up

# Show the changes without applying them
docker compose -f compose-import.yaml run --rm schema-import import-dry-run
```

Export and import both join the default network of this Compose project, so they work while `compose.yaml` or `compose-db.yaml` is running and the database is reachable as host `mysql`.

## Development

Run the pytest suite for the addon with `python -m pip install -r mitmproxy-addon/requirements-dev.txt && python -m pytest mitmproxy-addon` (Python 3.12 or later). It needs no database, network or environment variables. The `Test` workflow (`.github/workflows/test.yml`) runs it on every PR targeting `main` or `master` and on pushes to those branches. CI (`.github/workflows/docker.yml`) runs an unprivileged smoke test on every PR targeting `main` or `master`, checking out the explicit PR head SHA, building the image, and failing if the `mitmproxy` container is not running or has restarted. The `Docker CI / Check finished Docker CI` check also builds the PR head image for both `linux/amd64` and `linux/arm64` with read-only permissions and no publishing, preserving the existing required build check. Pushes to `main` or `master` smoke-test the pushed commit before publishing through the reusable Docker workflow at that same verified SHA. See [`AGENTS.md`](AGENTS.md) for contributor guidance.
