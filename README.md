<div align="center">

<img src="frontend/public/favicon.svg" alt="" width="72" height="72">

# saleVault

**Every sale. Biggest discount first.**

The sale sections of five fashion shops in one local catalog:<br>
sorted by discount, filtered to your sizes, with the price history of every item.

[![check](../../actions/workflows/check.yml/badge.svg?branch=main)](../../actions/workflows/check.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-171717)](LICENSE)
![Python 3.15](https://img.shields.io/badge/Python-3.15-171717?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-171717?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-171717?logo=sqlite&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-171717?logo=react&logoColor=white)
![TypeScript 7](https://img.shields.io/badge/TypeScript-7-171717?logo=typescript&logoColor=white)

[Features](#features) | [Screenshots](#screenshots) | [Quick start](#quick-start) | [Architecture](#architecture) | [Shops](#how-it-treats-the-shops) | [Documentation](#documentation) | [Disclaimer](#disclaimer)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/catalog-dark.webp">
  <img src=".github/assets/catalog-light.webp" alt="The catalog: items from five shops sorted by discount, with filters and their counts on the left" width="100%">
</picture>

</div>

A personal tool that runs entirely on your own computer. Nothing is hosted, there is no account, and the data stays in a local SQLite database. Supported shops: **PRM** (prm.com/ua), **Answear.ua**, **Saks85** (saks85.com), **Modivo** (modivo.ua) and **TSUM Outlet** (outlet.tsum.ua).

## Features

| Feature | What it does |
|---|---|
| **Biggest discount first** | The order the shops' own sites do not offer. Also by savings, price, newest, or the "honest" discount: against the lowest price of the last 30 days, where the shop reports it; the cards show it too. |
| **One catalog for all shops** | A shared category tree puts jackets from every shop in one place, and a brand sold by several shops is one entry. |
| **Only my sizes** | Save your sizes once and see only what you can actually buy. |
| **Filters with live counts** | Shop, gender, category, brand, size in stock, price, discount and text search. Every view has its own URL. |
| **The same item elsewhere** | See when another shop sells the very same item for less (matched by barcode, where the shops publish it). |
| **Price history** | A chart for every item, and **NEW** and **cheaper** badges since the previous run. |
| **Favorites** | Star an item and see how its price has moved since. |
| **Refresh from the app** | Progress for every shop, cancel, and resume where a run stopped. The same from the terminal. |
| **Careful with your data** | An interrupted run changes nothing until you resume it, an incomplete one never removes items, and migrations start with a backup. |
| **Light and dark** | Follows the system, works on a phone-sized screen and from the keyboard. |

## Screenshots

Taken from the built-in demo (`just demo`): the brands, items and prices are invented and the pictures are drawn. They follow your GitHub theme.

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/item-dark.webp">
        <img src=".github/assets/item-light.webp" alt="An item with its sizes, the lowest price of the last 30 days and a chart of the price history">
      </picture>
      <p align="center"><b>Item</b>: sizes, honest discount, price history</p>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/favorites-dark.webp">
        <img src=".github/assets/favorites-light.webp" alt="Starred items with the change of their price since they were starred">
      </picture>
      <p align="center"><b>Favorites</b>: how the price moved since you starred it</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/refresh-dark.webp">
        <img src=".github/assets/refresh-light.webp" alt="Five shops being refreshed at once, with progress bars, above the table of earlier runs">
      </picture>
      <p align="center"><b>Refresh</b>: progress, cancel, earlier runs</p>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/phone-dark.webp">
        <img src=".github/assets/phone-light.webp" alt="The catalog, the filters and an item on a phone-sized screen">
      </picture>
      <p align="center"><b>On a small screen</b>: catalog, filters, item</p>
    </td>
  </tr>
</table>

## Quick start

Linux, or WSL2 on Windows 11, with [uv](https://docs.astral.sh/uv/), Node.js 26, [pnpm](https://pnpm.io/) 12 and [just](https://just.systems/).

```bash
git clone https://github.com/levch6/saleVault.git && cd saleVault
just setup            # Python and Node packages, Playwright Chromium, git hooks
just demo             # look around first: an invented catalog, no shop is contacted
```

Then with real data:

```bash
just scrape prm       # about 17,500 items, 5 to 10 minutes
just start            # open http://localhost:8000
```

The [getting started](docs/getting-started.md) tutorial walks through it step by step.

<details>
<summary><b>With Docker, without installing anything else</b></summary>

<br>

```bash
git clone https://github.com/levch6/saleVault.git && cd saleVault
docker compose up --build    # then open http://localhost:8000 and press Refresh
```

The image includes Chromium; see [running with Docker](docs/guides/docker.md).

</details>

<details>
<summary><b>Everyday commands</b></summary>

<br>

| Command | What it does |
|---|---|
| `just start` | the app on http://localhost:8000 |
| `just scrape <shop>` | refresh one shop, or `all`; `--resume` continues an interrupted run |
| `just runs` | recent runs and what they changed |
| `just backup` | copy the database to `data/backups/` |
| `just dev` | API with auto-reload and Vite, for development |
| `just check` | linters, types, unused code, spelling, tests with coverage |
| `just e2e` | browser and accessibility tests over the demo catalog |

All of them: [command line](docs/reference/cli.md).

</details>

## Architecture

```mermaid
flowchart LR
  user(["You"]) --> ui

  subgraph computer["Your computer"]
    ui["UI<br/>React"] -->|"/api"| api["API<br/>FastAPI"]
    api -->|"Refresh"| scraper["Scraper<br/>a process per run"]
    cli["Terminal<br/>just scrape"] --> scraper
    api --> db[("SQLite")]
    scraper -->|"stage, then merge"| db
  end

  scraper -->|"about one request per second"| shops(["Public sale catalogs"])
```

1. **Plan.** The scraper reads the first page of a sale and splits the catalog into segments small enough to page through.
2. **Stage.** Every fetched page goes to a staging table. Progress, cancel and resume work from there.
3. **Check.** An empty sale fails the run. A sale that suddenly lost more than half of its items removes nothing until another run confirms it.
4. **Merge.** One transaction updates the catalog, the price history and the badges, so the UI never sees half a merge. Items leave the sale after two complete runs without them.

| Part | Technologies |
|---|---|
| Scraper | Python 3.15, curl_cffi, Playwright, Pydantic 2, tenacity |
| API and data | FastAPI, SQLAlchemy 2, Alembic, SQLite (WAL) |
| UI | React 19 with the React Compiler, TanStack Router and Query, Tailwind CSS 4, shadcn/ui, Recharts |
| Tooling | uv, pnpm, just, ruff, mypy, Biome, knip, pytest, Vitest, Playwright with axe, prek, GitHub Actions |

The catalog stays fast at 240,000 items: a page of the default list takes about 18 ms. The design behind it: [architecture](docs/concepts/architecture.md).

<details>
<summary><b>Project structure</b></summary>

<br>

```text
saleVault/
|-- backend/
|   |-- src/salevault/
|   |   |-- scraper/      transports, run lifecycle, one adapter per shop platform (sites/)
|   |   |-- db/           models, migrations, runs, the merge, backups
|   |   |-- domain/       discounts, brands, the shared category tree
|   |   |-- catalog/      lists, filters, facets, favorites, settings
|   |   |-- api/          FastAPI app and the launcher of runs
|   |   `-- cli.py        scrape, runs, db, serve
|   |-- demo/             the invented catalog behind `just demo`, browser tests and screenshots
|   `-- tests/            unit, integration, e2e (browser), live (real shops, by hand only)
|-- frontend/src/         routes, components, API client
|-- docs/                 tutorial, guides, concepts, reference, decision records
|-- Dockerfile            the whole app in one image
`-- justfile              every project command
```

</details>

## How it treats the shops

saleVault reads only the public sale catalog, through the same JSON API that the shop's website uses or, where the shop's `robots.txt` disallows that API, through its catalog pages, at about one request per second. By default it uses a lightweight HTTP client that presents the network profile of a regular Chrome browser, and a real Chromium window when a shop does not accept that client. It follows `robots.txt`, never logs in or touches account pages, and if a shop refuses requests it pauses once and then stops the run. It uses no proxies, no CAPTCHA solving and no stealth plugins. Details: [How a scrape works](docs/concepts/scraping.md#rules-the-scraper-follows).

## Documentation

| | |
|---|---|
| Start | [Getting started](docs/getting-started.md) |
| Guides | [Running with Docker](docs/guides/docker.md), [collecting data](docs/guides/scraping.md), [maintenance](docs/guides/maintenance.md), [development](docs/guides/development.md), [adding a shop](docs/guides/adding-a-shop.md) |
| Concepts | [Architecture](docs/concepts/architecture.md), [how a scrape works](docs/concepts/scraping.md), [prices, discounts and badges](docs/concepts/prices-and-badges.md) |
| Reference | [Command line](docs/reference/cli.md), [HTTP API](docs/reference/http-api.md), [configuration](docs/reference/configuration.md), [data model](docs/reference/data-model.md) |
| Why it is so | [Architecture decision records](docs/decisions/README.md) |

## Project status

A personal project, maintained in spare time. Issues and small pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).

## Disclaimer

saleVault is an independent, unofficial and non-commercial project. It is not affiliated with, authorized, sponsored or endorsed by PRM, Answear, Saks85, Modivo, TSUM or any of their affiliates. Shop names and trademarks belong to their respective owners and are used here only to identify the websites the tool works with.

- The tool is meant for personal use: browsing public sale catalogs more conveniently on your own computer. It is not intended for commercial use, for bulk collection or for republishing shop data.
- The project does not sell, publish or redistribute any shop data. This repository contains no scraped data; test fixtures are anonymized.
- You are solely responsible for how you use the software, including compliance with each shop's terms of use, its `robots.txt` and the laws that apply to you.
- The software is provided "as is", without warranty of any kind, as stated in the [license](LICENSE). The authors accept no liability for any use of it.

If you represent one of these shops and have concerns about this project, please open an issue. It will be answered promptly, and support for your shop will be removed on request.

## License

[MIT](LICENSE)
