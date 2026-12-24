# ADR-0011: Read TSUM Outlet's GraphQL API like its storefront

- **Status:** accepted
- **Date:** 2026-12-24

## Context

TSUM Outlet (outlet.tsum.ua) runs Magento 2 with a storefront rendered in the browser. Its pages are a shell of about 10 KB without products; the page's script loads everything from `/graphql`. The shop's `robots.txt` allows `/graphql` for every user agent, disallows almost every query string of the pages (`/*?`, so also `?p=N`) and asks for a crawl delay of 2 seconds.

The API answers only requests with an `Api-Key` header. It is not tied to an account: the storefront's public script computes it for every visitor from the current time and a constant in that script.

The outlet lists 3,815 items. The men's (1,000), women's (1,863) and kids' (649) sections of its menu hold 3,459 of them, 53 in two sections. The rest have no category and are in no section of the menu.

## Decision

1. Read the public catalog from `/graphql`, the path `robots.txt` allows, with one query: the products of a category, 60 per page. No login, account, cart or customer queries.
2. Send the same header as the storefront. This is the owner's decision. The constant is read from the shop's script at the start of every run; it is not stored, logged or committed. If the shop changes how the header is made, the run fails and the approach is reviewed.
3. Pause a random 1.0 to 1.6 s after every request, with one worker. This is longer than for the other shops but shorter than the crawl delay in `robots.txt`, also by the owner's decision; a run is about 60 requests.
4. Segments are the three sections of the menu. The first request filters by all three categories at once, so that its total counts unisex items once.
5. A run is complete at 95% of the shop's counts, a setting of this shop (`coverage`).
6. Everything else as in ADR-0002: stop on repeated refusals, no proxies, no CAPTCHA solving, no stealth tooling.

## Alternatives considered

- **Catalog pages:** they hold no products, and their pagination is disallowed.
- **A browser that lets the storefront make the requests:** the same requests and the same header, but slower, and with all the images, trackers and widgets of every page.
- **Asking the shop for access:** the cleanest way, still open; it needs an answer from the shop.
- **Reading the whole outlet instead of the sections:** adds about 350 items without a category or gender and doubles the requests.

## Consequences

- The first full dry run took 2.9 minutes and 61 requests, with no refusals, retries or invalid items, and found 3,395 of 3,459 items (98.1%). The missing ones are not lost between pages: some pages list a few items fewer than their size, and no item repeats.
- Items have a category path by name, sizes with sold-out and last-piece marks, and pictures. There is no lowest price of the last 30 days, and the color is only a number, so neither is stored.
- The shop rounds its percent to steps of 5 (33.3% is shown as 35%); the exact percent is computed from the prices, so it can differ from the shop's label.
- The header and the query belong to the shop's storefront and can change with any release; the adapter then fails loudly.
