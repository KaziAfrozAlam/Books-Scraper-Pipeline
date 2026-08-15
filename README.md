# Books-Scraper-Pipeline (The polite scraper)
A small, polite scraping pipeline for Books to Scrape: downloads the first
3 catalogue pages, visits all 60 book pages, turns messy HTML into clean,
validated JSON, survives a broken page without crashing, and ends every
run with an honest report.

## Target classification

- **Site:** Books to Scrape (https://books.toscrape.com), part of the
  toscrape.com scraping sandbox.
- **Why this site is appropriate:** toscrape.com describes it as a fictional
  bookstore built specifically for people to practise scraping on — it exists
  for exactly this purpose.
- **Scope:** the first 3 catalogue pages only (~60 books). No other pages,
  no other site.
- **robots.txt result:** `https://books.toscrape.com/robots.txt` returns a
  404 — no robots file found. A missing file is not permission, it is just a
  missing file; permission here comes from the site's own "built to be
  scraped" statement, not from robots.txt.
- **Data collected:** title, product URL, price, availability, rating,
  description, source page, fetch timestamp.


## How to run

```bash
git clone https://github.com/KaziAfrozAlam/Books-Scraper-Pipeline.git
cd Books-Scraper-Pipeline/scraper
pip install -r requirements.txt
python src/main.py
```

Outputs land in `output/books.json`, `output/errors.json`, and
`output/run-report.json`.

## Lane
Python 3.12+, using `requests`, `BeautifulSoup`, and `Pydantic`.

## Record schema

```json
{
  "title": "string",
  "product_url": "https url",
  "price_text": "string, e.g. '£51.77'",
  "price_gbp": "float",
  "availability_text": "string",
  "rating_text": "string or null",
  "description": "string or null",
  "source_page": "string url",
  "fetched_at": "ISO 8601 UTC timestamp"
}
```

## Politeness rules
- Identifying user-agent: `FlyRankInternshipA9/1.0 (+repo link)`
- 10-second timeout on every request
- 0.5-second delay between real requests (not for cached pages)
- Status code checked before parsing; only 200 is treated as success
- Local HTML cache so repeated development runs don't hit the site again
- Retries once on timeout/5xx; never retries 404/403

## Failure handling

One deliberately broken URL (a 404) is used to test that the pipeline
survives a bad page without crashing. To reproduce, uncomment the
`book_urls.append(FAKE_BOOK_URL)` line in `discover_catalogue_pages_and_books()`.

Sample run-report.json with the broken URL active:

​```json
{
  "start_time": "2026-08-14T20:02:06Z",
  "duration_seconds": 2.42,
  "pages_fetched": 0,
  "cache_hits": 63,
  "valid_records": 60,
  "invalid_records": 0,
  "failed_pages": 1
}
​```

The 404 is logged and skipped — not retried — and the 60 good records
are unaffected.

## Why no browser was needed
The book data (title, price, description, etc.) is present directly in
the server-rendered HTML — there's no JavaScript rendering step required
to see it. Using a headless browser here would only add CPU/memory cost
and slow the run down for no benefit.

## Ethics note
This scraper only touches a public sandbox built specifically for
scraping practice. In general: use an official API when one exists,
never bypass logins/paywalls/blocks, and only collect the data you
actually need.

## Known limitation
Retries are limited to a single retry with a fixed 0.5s delay rather than
exponential backoff with jitter — good enough for a sandbox, but a
production scraper should back off progressively and respect a
`Retry-After` header if the server sends one.

## CSV export
`output/books.csv` mirrors `books.json`. Since CSV has no `null`, the
optional `rating_text` and `description` fields are written as empty
strings when missing. `description` may also contain commas or quotes,
which are safely handled by Python's `csv` module's quoting.

## Selector fixtures
`tests/fixtures/` contains two hand-crafted HTML fixtures — one with a
missing description, one with extra whitespace — used to test the
extraction logic without hitting the live site. Run with:
`python tests/test_extraction.py` or `pytest tests/ -v`.

## Retry like a pro
`fetch_page` retries up to 3 times on timeouts, HTTP 429, and 5xx errors,
using exponential backoff with jitter (1s, 2s, 4s + up to 0.5s random),
and honors the server's `Retry-After` header when present instead of
guessing. 404 and 403 are never retried. Every attempt is logged as a
structured line: `url=... status=... attempt=... outcome=...`.

## Changed since last run
Each record is hashed (SHA-256 over all fields except `fetched_at`,
which always changes) and compared against `output/record-hashes.json`
from the previous run. The run prints a summary of new / changed /
unchanged / gone records, then updates the snapshot for next time.

## Tiny dashboard
`output/dashboard.html` is a self-contained static page summarizing the
latest run: record count, price range, failed pages, cache hits, and
new/changed/gone counts from change detection. Open it directly in a
browser — no server needed.

![Dashboard screenshot](docs/dashboard-screenshot.png)

I will not reuse this code on another site without checking its rules
and terms first.