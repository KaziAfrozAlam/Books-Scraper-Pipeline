# The Polite Scraper

The Polite Scraper is a beginner-readable Python 3.12+ web scraping pipeline for the public practice site [Books to Scrape](https://books.toscrape.com/). It processes exactly the first three catalogue pages, discovers the book detail links from those pages, validates normalized records with Pydantic, and writes JSON outputs.

This implementation lives under `ai-version/` so it stays isolated from the existing hand-built scraper at the repository root.

## Target classification

- **Target:** Books to Scrape (`https://books.toscrape.com/`).
- **Classification:** public scraping practice sandbox for learning.
- **Scope:** exactly the first 3 catalogue pages only.
- **Data collected:** only title, product URL, price, availability, rating, description, source catalogue page, fetch timestamp, and normalized GBP price.
- **Reuse rule:** this scraper must not be reused on another website without checking that site's rules and terms first.

## Robots.txt result

I checked `https://books.toscrape.com/robots.txt`; it returned **404 Not Found**. A missing `robots.txt` file is not permission. This project treats Books to Scrape as appropriate because it is a public sandbox made for scraping practice, and still limits scope and request rate.

## Why Books to Scrape is appropriate

Books to Scrape is intentionally designed as a practice bookstore for scraper training. It is suitable for this assignment because the data is fake, public, small, and server-rendered.

## Installation

```bash
cd ai-version
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Copy-paste run command

```bash
cd ai-version && python src/main.py
```

## Python version and dependencies

- Python 3.12+
- `requests` for HTTP
- `beautifulsoup4` for parsing
- `pydantic` for validation
- `pytest` for deterministic local tests
- Built-in `json`, `pathlib`, `datetime`, `time`, and `urllib.parse`

## Project structure

```text
ai-version/
├── src/
│   └── main.py
├── output/
│   ├── books.json
│   ├── errors.json
│   └── run-report.json
├── tests/
│   ├── fixtures/
│   └── test_pipeline.py
├── README.md
└── requirements.txt
```

## Record schema

Each valid `books.json` record contains:

```json
{
  "title": "A Light in the Attic",
  "product_url": "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
  "price_text": "£51.77",
  "price_gbp": 51.77,
  "availability_text": "In stock (22 available)",
  "rating_text": "Three",
  "description": "...",
  "source_page": "https://books.toscrape.com/catalogue/page-1.html",
  "fetched_at": "2026-08-06T10:00:00Z"
}
```

If a description is absent, `description` is `null`. Missing data is not invented.

## Politeness rules

- **User-Agent:** `FlyRankInternship-A9/1.0 (+https://github.com/example/the-polite-scraper)`
- **Timeout:** 10 seconds.
- **Delay:** at least 500 ms after every real HTTP request.
- **Status handling:** only HTTP 200 is success; 403 and 404 fail without retry.
- **Retry handling:** timeout and 5xx are retried exactly once after a short wait.
- **Cache behavior:** cached pages are read locally from `ai-version/cache/` and reported as `CACHE HIT`; real requests are reported as `FETCH` with response size and cached for later runs. HTML is never printed. The cache directory is runtime-only and ignored by Git.

## Validation behavior

The Pydantic model requires all raw fields plus numeric `price_gbp`. `product_url` must be absolute HTTPS. Records that fail extraction, normalization, or validation are written to `output/errors.json` with a useful reason and are not included in `output/books.json`.

## Failure handling

Each book detail page is processed independently. If one page fails, the run logs the error, skips that page, and continues. To safely test this without hammering the real site, call `main(include_broken_url=True)` from Python; this appends one deliberately fake local test URL and confirms the run survives.

## Idempotency

The scraper rewrites `output/books.json`, `output/errors.json`, and `output/run-report.json` on each run from the canonical absolute `product_url` identity. Running twice does not append duplicates or turn 60 records into 120.

## Example run report

```json
{
  "started_at": "2026-08-15T12:00:00Z",
  "duration_seconds": 35.42,
  "pages_fetched": 63,
  "cache_hits": 0,
  "valid_records": 60,
  "invalid_records": 0,
  "failed_pages": 0
}
```

On a second run, `pages_fetched` should drop and `cache_hits` should increase because cached HTML is reused.

## Honest limitation

This scraper is intentionally scoped to one simple, server-rendered sandbox. It does not implement distributed scheduling, proxy rotation, JavaScript rendering, persistence beyond JSON files, or a generic multi-site rules engine.

## Why the core assignment does not require a browser

Books to Scrape serves the needed book data directly in HTML. Because the target pages do not require JavaScript rendering to expose the assigned fields, `requests` plus BeautifulSoup is simpler, faster, and more polite than Selenium or Playwright.

## Ethics principle

Prefer an official API when one exists. Never bypass logins, paywalls, CAPTCHAs, or blocks. Collect only the fields necessary for the stated purpose, and review each site's rules before scraping.

## Verification checkpoints

After a successful live run, verify:

```bash
python - <<'PY'
import json
from pathlib import Path
out = Path('output')
books = json.loads((out / 'books.json').read_text())
errors = json.loads((out / 'errors.json').read_text())
report = json.loads((out / 'run-report.json').read_text())
raw_fields = {'title','product_url','price_text','availability_text','rating_text','description','source_page','fetched_at'}
print('valid_records', len(books))
print('unique_urls', len({b['product_url'] for b in books}))
print('raw_fields_present', all(raw_fields <= b.keys() for b in books))
print('numeric_price_gbp', all(isinstance(b['price_gbp'], float) for b in books))
print('absolute_https_urls', all(b['product_url'].startswith('https://') for b in books))
print('null_descriptions', sum(1 for b in books if b['description'] is None))
print('errors', len(errors))
print('run_report', report)
PY
```

Also check terminal output for `catalogue_pages=3`, `discovered=60`, `unique_urls=60`, `FETCH` on first live run, and `CACHE HIT` on later runs. Run `python -m pytest tests -q` to confirm the five deterministic parser/unit tests pass without internet access.
