from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

ROOT_DIR = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT_DIR / "cache"
OUTPUT_DIR = ROOT_DIR / "output"
BASE_URL = "https://books.toscrape.com/"
START_CATALOGUE_URL = urljoin(BASE_URL, "catalogue/page-1.html")
MAX_CATALOGUE_PAGES = 3
USER_AGENT = "FlyRankInternship-A9/1.0 (+https://github.com/example/the-polite-scraper)"
TIMEOUT_SECONDS = 10
REQUEST_DELAY_SECONDS = 0.5
BROKEN_BOOK_URL = urljoin(BASE_URL, "catalogue/this-book-does-not-exist_9999/index.html")


class FetchError(Exception):
    """Raised when a page cannot be fetched successfully."""


class BookRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    product_url: str
    price_text: str = Field(min_length=1)
    price_gbp: float = Field(ge=0)
    availability_text: str = Field(min_length=1)
    rating_text: str | None
    description: str | None
    source_page: str = Field(min_length=1)
    fetched_at: str = Field(min_length=1)

    @field_validator("product_url")
    @classmethod
    def product_url_must_be_absolute_https(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("product_url must be an absolute HTTPS URL")
        return value


class RunStats:
    def __init__(self) -> None:
        self.pages_fetched = 0
        self.cache_hits = 0
        self.failed_pages = 0


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def ensure_dirs() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def print_target_classification() -> None:
    print("Target: Books to Scrape public scraping practice sandbox")
    print("Scope: process exactly the first 3 catalogue pages and required book fields only")
    print("Reuse: do not use this scraper on another website without checking that site's rules and terms")


def read_or_fetch(url: str, cache_name: str, stats: RunStats) -> str:
    ensure_dirs()
    cache_path = CACHE_DIR / cache_name
    if cache_path.exists():
        html = cache_path.read_text(encoding="utf-8")
        stats.cache_hits += 1
        print(f"CACHE HIT {url} -> {cache_name} ({len(html.encode('utf-8'))} bytes)")
        return html

    headers = {"User-Agent": USER_AGENT}
    for attempt in (1, 2):
        try:
            response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
            time.sleep(REQUEST_DELAY_SECONDS)
        except requests.Timeout as exc:
            if attempt == 1:
                time.sleep(1)
                continue
            raise FetchError(f"timeout fetching {url}") from exc
        except requests.RequestException as exc:
            raise FetchError(f"request error fetching {url}: {exc}") from exc

        if response.status_code == 200:
            response.encoding = response.encoding or "utf-8"
            html = response.text
            cache_path.write_text(html, encoding="utf-8")
            stats.pages_fetched += 1
            print(f"FETCH {url} -> {cache_name} ({len(html.encode('utf-8'))} bytes)")
            return html
        if response.status_code in {403, 404}:
            raise FetchError(f"HTTP {response.status_code} for {url}; not retrying")
        if response.status_code >= 500 and attempt == 1:
            time.sleep(1)
            continue
        raise FetchError(f"HTTP {response.status_code} for {url}")

    raise FetchError(f"failed to fetch {url}")


def catalogue_cache_name(page_number: int) -> str:
    return f"catalogue-page-{page_number}.html"


def book_cache_name(product_url: str) -> str:
    slug = product_url.rstrip("/").split("/")[-2]
    safe_slug = re.sub(r"[^a-zA-Z0-9_.-]", "-", slug)
    return f"book-{safe_slug}.html"


def discover_book_urls(stats: RunStats) -> tuple[list[tuple[str, str]], int, int]:
    discovered: list[tuple[str, str]] = []
    page_url = START_CATALOGUE_URL
    pages_processed = 0

    while page_url and pages_processed < MAX_CATALOGUE_PAGES:
        page_number = pages_processed + 1
        html = read_or_fetch(page_url, catalogue_cache_name(page_number), stats)
        pages_processed += 1
        soup = BeautifulSoup(html, "html.parser")

        for link in soup.select("article.product_pod h3 a[href]"):
            discovered.append((urljoin(page_url, link["href"]), page_url))

        next_link = soup.select_one("li.next a[href]")
        page_url = urljoin(page_url, next_link["href"]) if next_link else ""

    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for product_url, source_page in discovered:
        if product_url not in seen:
            unique.append((product_url, source_page))
            seen.add(product_url)

    print(f"catalogue_pages={pages_processed}")
    print(f"discovered={len(discovered)}")
    print(f"unique_urls={len(unique)}")
    return unique, pages_processed, len(discovered)


def extract_book(html: str, product_url: str, source_page: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    product_main = soup.select_one("div.product_main")
    if product_main is None:
        raise ValueError("missing product information area")

    title_tag = product_main.select_one("h1")
    price_tag = product_main.select_one("p.price_color")
    availability_tag = product_main.select_one("p.availability")
    if not (title_tag and price_tag and availability_tag):
        raise ValueError("missing one or more required product fields")

    rating_tag = product_main.select_one("p.star-rating")
    rating_text = None
    if rating_tag:
        rating_text = next((name for name in rating_tag.get("class", []) if name != "star-rating"), None)

    description_tag = soup.select_one("#product_description ~ p")
    return {
        "title": title_tag.get_text(strip=True),
        "product_url": product_url,
        "price_text": price_tag.get_text(strip=True),
        "availability_text": availability_tag.get_text(" ", strip=True),
        "rating_text": rating_text,
        "description": description_tag.get_text(" ", strip=True) if description_tag else None,
        "source_page": source_page,
        "fetched_at": utc_now(),
    }


def normalize_price(price_text: str) -> float:
    match = re.fullmatch(r"£(\d+(?:\.\d{2})?)", price_text.strip())
    if not match:
        raise ValueError(f"invalid GBP price text: {price_text!r}")
    return float(match.group(1))


def validate_record(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    try:
        candidate = {**raw, "price_gbp": normalize_price(raw["price_text"])}
        book = BookRecord(**candidate)
        return book.model_dump(), None
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        return None, {"record": raw, "reason": str(exc)}


def scrape_books(book_refs: list[tuple[str, str]], stats: RunStats, include_broken_url: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    refs = list(book_refs)
    if include_broken_url:
        refs.append((BROKEN_BOOK_URL, START_CATALOGUE_URL))

    valid_by_url: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    for product_url, source_page in refs:
        try:
            html = read_or_fetch(product_url, book_cache_name(product_url), stats)
            raw = extract_book(html, product_url, source_page)
            valid, error = validate_record(raw)
            if valid:
                valid_by_url[valid["product_url"]] = valid
            elif error:
                errors.append(error)
        except Exception as exc:  # keep one failed page from stopping the run
            stats.failed_pages += 1
            errors.append({"url": product_url, "source_page": source_page, "reason": str(exc)})
            print(f"SKIP {product_url}: {exc}")
    return list(valid_by_url.values()), errors


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def write_outputs(valid: list[dict[str, Any]], errors: list[dict[str, Any]], stats: RunStats, started_at: float) -> dict[str, Any]:
    ensure_dirs()
    write_json(OUTPUT_DIR / "books.json", valid)
    write_json(OUTPUT_DIR / "errors.json", errors)
    report = {
        "started_at": datetime.fromtimestamp(started_at, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "duration_seconds": round(time.time() - started_at, 2),
        "pages_fetched": stats.pages_fetched,
        "cache_hits": stats.cache_hits,
        "valid_records": len(valid),
        "invalid_records": len(errors),
        "failed_pages": stats.failed_pages,
    }
    write_json(OUTPUT_DIR / "run-report.json", report)
    print(json.dumps(report, indent=2))
    return report


def main(include_broken_url: bool = False) -> dict[str, Any]:
    started_at = time.time()
    stats = RunStats()
    print_target_classification()
    book_refs, _, _ = discover_book_urls(stats)
    valid, errors = scrape_books(book_refs, stats, include_broken_url=include_broken_url)
    print(f"valid_records={len(valid)}")
    print(f"invalid_records={len(errors)}")
    return write_outputs(valid, errors, stats, started_at)


if __name__ == "__main__":
    main()
