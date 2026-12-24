# Configuration

saleVault works without any configuration. Defaults live in code; a few paths and the server address can be changed with environment variables.

## Environment variables

Set them in the environment or in a `.env` file at the repository root (not committed); `.env.example` lists them all, commented out.

| Variable | Default | Meaning |
|---|---|---|
| `SALEVAULT_DATA_DIR` | `<repo>/data` | where the database, backups, archives, logs and browser profiles live |
| `SALEVAULT_FRONTEND_DIST` | `<repo>/frontend/dist` | the built UI that `salevault serve` serves |
| `SALEVAULT_HOST` | `127.0.0.1` | address the server binds to |
| `SALEVAULT_PORT` | `8000` | port the server listens on |
| `SALEVAULT_ALLOWED_HOSTS` | `["localhost", "127.0.0.1"]` | host names the API answers to (JSON list); requests for any other `Host` are refused |
| `SALEVAULT_CHROMIUM_SANDBOX` | `true` | run the scraper's Chromium (browser transport) in its sandbox. The container image sets it to `false`, because Docker does not allow the user namespaces the sandbox needs. Some Linux distributions restrict them too (Ubuntu 23.10 and later, through AppArmor); prefer allowing them for Chromium over turning the sandbox off |
| `SALEVAULT_CONTAINER` | unset | set by the container image: `salevault serve` then notes that the published port is the boundary instead of warning about binding to all interfaces |

The server binds to localhost on purpose: the API has no authentication and is meant for your own browser only. It also refuses requests for unknown host names (so a web page cannot point its own domain at your machine) and writes sent from other sites. `salevault serve` warns when it is asked to listen on anything but loopback.

## User settings

Saved sizes are stored in the database (`settings` table) and edited on the Settings page or through `PUT /api/settings`.

## Shop settings

Each shop has a config in `backend/src/salevault/scraper/sites/registry.py`: origin, paths, locale, number of workers, transport, headless mode and how the shop's gender sections map to the app's genders. See [Adding a shop](../guides/adding-a-shop.md) for every field.

## Run defaults

Fixed in code (`RunOptions` in `scraper/runner.py`):

| Setting | Value |
|---|---|
| Pause after each request, per worker | random 0.8 to 1.6 s |
| Request budget per run | the planned pages plus 25% and 50 requests, at most 10,000 |
| Retries for timeouts, network errors and 5xx | 4, backoff 2, 4, 8, 16 s plus jitter |
| On 403 or 429 | the first one pauses every worker for 60 s; the next one stops the run |
| Malformed items | more than 20% of a page stops the run (the item schema changed) |
| Waiting for the database | a write waits up to 120 s for another writer (a merge takes up to about 40 s) |
| Segment size limit | 96% of what one query can reach (9,600 items) |
| Completeness for `success` | 98% per segment and 99% overall |

Fixed in code (`scraper/service.py` and `db/runs.py`):

| Setting | Value |
|---|---|
| Empty catalog | the run fails and changes nothing |
| Sharp drop | a complete run with less than half the items of the last full run is `partial` until another run confirms it (for catalogs of 100 items or more) |
| Resume | an interrupted run can be continued for 24 hours after it started |

## Data directory

```
data/
  salevault.db        SQLite database (WAL mode, so -wal and -shm files appear next to it)
  backups/            just backup
  raw/<shop>/         raw API responses, last 2 runs
  logs/               logs of runs started from the app, last 20
  browser/<shop>/     browser profile for the browser transport
```
