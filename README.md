# Books-Scraper-Pipeline (The polite scraper)
A polite, respectful web scraper for Books to Scrape — fetches, extracts, normalizes, and schema-validates 60 book records into JSON, with caching, retries, and an honest run report.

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

I will not reuse this code on another site without checking its rules and
terms first.
