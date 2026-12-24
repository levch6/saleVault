# How a scrape works

A run reads every item of one shop's sale section and merges it into the catalog. This page explains how it does that and the rules it follows. To run scrapes, see [Collecting data](../guides/scraping.md).

## Rules the scraper follows

saleVault is a personal, non-commercial tool. It is built to read a shop the way one person browsing the sale would, only more patiently.

- **Public data only.** It reads the public sale catalog: no login, no account, no checkout, no personal data.
- **The shop's own data, the shop's own way.** It uses the same JSON catalog API that the shop's website calls in your browser. When a shop's `robots.txt` disallows that API (Modivo), it reads the catalog pages instead, the same pages a visitor loads, and takes the product list from the data embedded in them. Modivo embeds that data as a script; it is read as data and never run ([ADR-0007](../decisions/0007-reading-modivo.md)). Saks85 has no catalog API and embeds no product data, so its product cards are read from the markup of its catalog pages.
- **Polite pace.** Each worker waits a random 0.8 to 1.6 s after every request. TSUM Outlet gets a longer pause, 1.0 to 1.6 s. PRM, Saks85 and TSUM Outlet use one worker, Answear.ua and Modivo two. A run may make at most 25% more requests than the pages it planned (and never more than 10,000).
- **robots.txt.** The paths it uses (the start page, the sale page, the catalog API or the catalog pages) are not disallowed by the shops' `robots.txt`. It never touches disallowed paths such as the cart, checkout, account pages or, for Modivo, its APIs. Modivo's `robots.txt` disallows most filters of its catalog pages and allows exactly one discount filter, the one its sale page uses (`discount:~r-5-99`); that is the only filter the scraper uses. Saks85 is a deliberate edge case, by the owner's decision: its `robots.txt` disallows `/*?page=`, the spelling of its own pagination links, so its pages after the first are read through OpenCart's non-SEO URL of the same listing with `&page=N`. No rule matches that URL, but it reaches the paged listings the `?page=` rule is meant to keep crawlers off ([ADR-0008](../decisions/0008-reading-saks85.md)). TSUM Outlet's `robots.txt` allows its `/graphql` API and asks for a crawl delay of 2 s; by the owner's decision the pause is shorter. Its API also expects a header that the shop's storefront computes, and the scraper sends the same one ([ADR-0011](../decisions/0011-reading-tsum-outlet.md)).
- **Stops when refused.** The first HTTP 403 or 429 of a run pauses every worker for 60 s, including one that was about to retry another request; any further refusal in the same run stops it and reports it.
- **No evasion tooling.** No proxies or IP rotation, no CAPTCHA solving, no stealth browser plugins.
- **Nothing is redistributed.** Data stays in a local database on your machine. The repository contains no scraped data.

## Transports

A transport is how requests reach the shop. Both apply the rules above in the same way.

- **HTTP** (`http`): curl_cffi, a lightweight HTTP client that uses its built-in Chrome profile, so the shop sees a client with the network fingerprint of a regular Chrome browser. No browser window.
- **Browser** (`browser`): a real Chromium started by Playwright. It opens the shop's start page like a visitor, then calls the catalog API with `fetch` from that page, exactly as the shop's own frontend does, or, for a shop read through its catalog pages, navigates from page to page. PRM and Answear.ua do not serve Playwright's headless mode, so the browser runs as a normal visible window (through WSLg on Windows). Chromium's own sandbox is on, except in the container image.
- **Auto** (`auto`, the default): try the HTTP client; if the shop answers its start page with 403, before any catalog request, use the browser. That is the only case that switches clients: a 429 asks for less traffic and stops the run, and so does a network error.

Background: [ADR-0002](../decisions/0002-fetching-through-the-shop-api.md) and, for catalog pages, [ADR-0006](../decisions/0006-reading-catalog-pages.md).

## Segmentation

The Answear platform's catalog API returns 80 items per page and at most 125 pages for one query, so one query can reach at most 10,000 items. Bigger catalogs are split into segments that each fit:

1. A first request without filters returns the total count, the gender facet and the price range.
2. The catalog is split by gender. Any segment above 9,600 items (96% of the cap, leaving room for changes during the run) is split in two by price, `[low, mid]` and `[mid + 1, high]`, until it fits.
3. The first page of every segment is fetched while planning and reused.
4. Inside a segment, pages are fetched in the shop's popularity order, which keeps pages the most stable.

Splitting by gender first also tags items: an item seen in both the men and women segments is unisex. Details and alternatives: [ADR-0003](../decisions/0003-segmentation-by-gender-and-price.md).

Saks85's catalog pages hold 12 items each, with no known depth limit. Its segments are every gender (men, women) in every top-level category of the sale (clothing, shoes, accessories, home fragrance), as the shop's menus link to them; there is no price split. Page 1 of a segment is the path its menu links to, later pages are `index.php?route=product/category&path=...&filter_ocfilter=...&page=N`. The first request is the sale page, which gives the total count. When nothing in a section is on sale, the shop drops the filters and shows the whole section at full price; the scraper compares the filters a page applied with the ones it asked for and counts such a section as empty.

Modivo's catalog pages hold 72 items each and have no depth limit (the last page of the whole sale is served; a page past the end answers 404, which counts as an empty page). Its segments are the sales of the men's, women's and kids' sections of the catalog, `/c/<section>/discount:~r-5-99` with `?p=N` for later pages; there is no price split. The first request is the whole sale, which gives the total count.

TSUM Outlet's API serves 60 items per page. Its segments are the men's, women's and kids' sections of its menu, with no price split. The first request asks for all three sections at once, which gives the total count. Items that no menu section holds (about 350, without a category) are not read.

## Run lifecycle

```
running --+-- every segment complete ---------> merge ---------------------> success
          |
          +-- a segment short, debug limit,
          |   or a sharp drop in size ----------> merge (remove nothing) ---> partial
          |
          +-- error, refused by the shop,
          |   or an empty sale -----------------> keep staged pages --------> failed
          |
          +-- Ctrl+C or Cancel -----------------> keep staged pages --------> cancelled
```

1. **Start.** The run takes a per-shop lock (at most one active run per shop, enforced by a unique index). A run whose process is gone is marked failed first; the app also marks such runs whenever it lists them. The process is identified by its pid and start time, so a reused pid never counts as the scraper, and a scraper that slept with the computer still does. (If the start time is unknown, a run without progress for 15 minutes counts as dead.) The browser opens only after the lock is taken.
2. **Plan.** The segment plan is stored with the run, so a resumed run continues the same plan.
3. **Fetch.** Every page is staged in the database and recorded as a checkpoint; progress (and, while planning, a heartbeat) is updated as it goes. Each response is validated: a malformed page fails the run with a contract error and the response is archived. A single malformed item is skipped and counted, but more than 20% of a page means the shop changed its schema, and the run fails instead of fetching the rest for nothing.
4. **Check.** A run is complete when every segment reached 98% of its count and the whole run 99% of the shop's total (95% for TSUM Outlet, whose pages list about 2% fewer items than it counts). The shop's own count can be wrong too, when its pages change: a sale that comes back empty fails the run, and a complete run with less than half the items of the last full run is `partial` until another run confirms the drop.
5. **Merge.** One transaction merges the staged items into the catalog, writes price history, computes the statistics and records the run's status, so the catalog never shows a merged run that is still `running`. Items not seen are only counted against them on a `success` run, and leave the sale after two successful runs in a row without them; a single miss changes nothing.
6. **Clean up.** Staging is cleared, statistics are refreshed (`ANALYZE`), and the database is compacted if a lot of space is free.

Transient problems (timeouts, network errors, 5xx) are retried up to 4 times with backoff of 2, 4, 8 and 16 s. `--resume` continues a failed or cancelled run from its checkpoints, up to 24 hours after it started: the merge records every staged price as seen now. If the merge itself fails, it is rolled back and the staged pages stay, so a resume simply merges again. Background: [ADR-0004](../decisions/0004-price-history-and-staged-runs.md).

## Categories

The catalog filter uses one category tree shared by every shop (Clothing > Jackets, Shoes > Sneakers and so on; gender is a filter of its own). Every product gets a place in it from what its shop says: the shop's category path, the product name and the subtitle. The rules and their order are in [ADR-0009](../decisions/0009-shared-category-tree.md); `salevault db recategorize` shows how well each shop is covered. The shops' own categories below are kept as well; the item drawer shows them.

The Answear platform's API can return the shop's full category tree on the first request; the run stores it and the merge takes parents and depth from it. Each item is linked to its categories and all their ancestors, so filtering on a branch finds everything below it. Background: [ADR-0005](../decisions/0005-category-tree-from-the-api.md).

Saks85's cards name no category: each item gets the top-level category of the segment it was seen in (clothing, shoes, accessories or home fragrance), named as the shop's page heading names it.

Modivo's listing names no category for an item (only the section the page belongs to), so its items have none.

## Memory

A run keeps only light summaries in memory: item ids with their gender bits, per-segment ids, a discount histogram and the top 50 items. Full records stay in the database staging table; only `--dry-run` and `--jsonl` keep them in memory. A 140,000-item run peaks at about 0.5 GB.
