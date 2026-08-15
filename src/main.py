import time
import json
import re
import requests
import csv
import random
import logging
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from pydantic import BaseModel, ValidationError, HttpUrl


# ---------- Config ----------

USER_AGENT = "FlyRankInternshipA9/1.0 (+https://github.com/KaziAfrozAlam/Books-Scraper-Pipeline)"
TIMEOUT = 10
DELAY_SECONDS = 0.5
MAX_CATALOGUE_PAGES = 3
CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)

BASE_CATALOGUE_URL = "https://books.toscrape.com/catalogue/page-1.html"

FAKE_BOOK_URL = "https://books.toscrape.com/catalogue/this-book-does-not-exist_9999/index.html"

stats = {
    "pages_fetched": 0,
    "cache_hits": 0,
    "failed_pages": 0,
}


# ---------- Schema ----------

class Book(BaseModel):
    title: str
    product_url: HttpUrl
    price_text: str
    price_gbp: float
    availability_text: str
    rating_text: str | None
    description: str | None
    source_page: str
    fetched_at: str


class FetchError(Exception):
    """Raised when a page cannot be fetched, even after retrying."""
    pass


# ---------- Fetch ----------

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
)
logger = logging.getLogger("scraper")

MAX_RETRIES = 3  # total attempts = 1 + MAX_RETRIES
BASE_BACKOFF = 1.0  # seconds


def log_structured(url: str, status, attempt: int, outcome: str):
    """One structured log line: url, status, attempt, outcome — searchable by both people and programs."""
    logger.info(
        "url=%s status=%s attempt=%d outcome=%s",
        url, status, attempt, outcome,
    )


def fetch_page(url: str, cache_filename: str) -> str:
    """Fetch a page politely, using a local cache if available.
    Retries with exponential backoff + jitter on timeout/5xx, respects Retry-After.
    Never retries 404/403."""
    cache_path = CACHE_DIR / cache_filename

    if cache_path.exists():
        html = cache_path.read_text(encoding="utf-8")
        stats["cache_hits"] += 1
        print(f"CACHE HIT — {cache_filename} ({len(html)} bytes)")
        return html

    headers = {"User-Agent": USER_AGENT}
    attempt = 0

    while attempt <= MAX_RETRIES:
        attempt += 1
        try:
            response = requests.get(url, headers=headers, timeout=TIMEOUT)
            response.encoding = "utf-8"
            time.sleep(DELAY_SECONDS)

            if response.status_code == 200:
                html = response.text
                cache_path.write_text(html, encoding="utf-8")
                stats["pages_fetched"] += 1
                log_structured(url, 200, attempt, "success")
                print(f"FETCH — {cache_filename} ({len(html)} bytes)")
                return html

            if response.status_code in (404, 403):
                log_structured(url, response.status_code, attempt, "fatal_no_retry")
                raise FetchError(f"{url} returned {response.status_code} — not retrying")

            if response.status_code == 429 or response.status_code >= 500:
                if attempt > MAX_RETRIES:
                    log_structured(url, response.status_code, attempt, "giving_up")
                    raise FetchError(f"{url} returned {response.status_code} after {attempt} attempts")

                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    wait = float(retry_after)
                else:
                    wait = (BASE_BACKOFF * (2 ** (attempt - 1))) + random.uniform(0, 0.5)

                log_structured(url, response.status_code, attempt, f"retrying_in_{wait:.1f}s")
                time.sleep(wait)
                continue

            log_structured(url, response.status_code, attempt, "fatal_unexpected_status")
            raise FetchError(f"{url} returned {response.status_code}")

        except requests.exceptions.Timeout:
            if attempt > MAX_RETRIES:
                log_structured(url, "timeout", attempt, "giving_up")
                raise FetchError(f"{url} timed out after {attempt} attempts")
            wait = (BASE_BACKOFF * (2 ** (attempt - 1))) + random.uniform(0, 0.5)
            log_structured(url, "timeout", attempt, f"retrying_in_{wait:.1f}s")
            time.sleep(wait)
            continue

    raise FetchError(f"{url} failed after {attempt} attempts")


# ---------- Discover & extract ----------

def discover_catalogue_pages_and_books():
    """Walk the first 3 catalogue pages via the 'next' link, collecting book URLs."""
    book_urls = []
    page_url = BASE_CATALOGUE_URL
    page_number = 1

    while page_url and page_number <= MAX_CATALOGUE_PAGES:
        cache_filename = f"catalogue-page-{page_number}.html"
        html = fetch_page(page_url, cache_filename)
        soup = BeautifulSoup(html, "html.parser")

        for article in soup.select("article.product_pod"):
            link_tag = article.select_one("h3 a")
            if link_tag and link_tag.get("href"):
                absolute_url = urljoin(page_url, link_tag["href"])
                book_urls.append(absolute_url)

        next_tag = soup.select_one("li.next a")
        if next_tag and next_tag.get("href") and page_number < MAX_CATALOGUE_PAGES:
            page_url = urljoin(page_url, next_tag["href"])
            page_number += 1
        else:
            break

    #book_urls.append(FAKE_BOOK_URL)   #uncomment to test failure handling

    unique_urls = list(dict.fromkeys(book_urls))

    print(f"catalogue_pages={page_number}")
    print(f"discovered={len(book_urls)}")
    print(f"unique_urls={len(unique_urls)}")

    return unique_urls


def cache_filename_for_book(product_url: str) -> str:
    """Turn a book URL into a safe, unique cache filename."""
    slug = product_url.rstrip("/").split("/")[-2]
    return f"book-{slug}.html"


def extract_book_record(product_url: str, source_page: str) -> dict:
    """Fetch one book detail page and pull out the 8 raw fields."""
    cache_filename = cache_filename_for_book(product_url)
    html = fetch_page(product_url, cache_filename)
    soup = BeautifulSoup(html, "html.parser")

    product_main = soup.select_one("div.product_main")
    title = product_main.select_one("h1").get_text(strip=True)
    price_text = product_main.select_one("p.price_color").get_text(strip=True)
    availability_text = product_main.select_one("p.availability").get_text(strip=True)

    rating_tag = product_main.select_one("p.star-rating")
    rating_classes = rating_tag.get("class", []) if rating_tag else []
    rating_text = next((c for c in rating_classes if c != "star-rating"), None)

    description_tag = soup.select_one("#product_description ~ p")
    description = description_tag.get_text(strip=True) if description_tag else None

    return {
        "title": title,
        "product_url": product_url,
        "price_text": price_text,
        "availability_text": availability_text,
        "rating_text": rating_text,
        "description": description,
        "source_page": source_page,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


def extract_all_books(book_urls: list[str]) -> list[dict]:
    """Extract raw records for every book URL. One bad page is skipped, not fatal."""
    records = []
    for url in book_urls:
        try:
            record = extract_book_record(url, source_page=BASE_CATALOGUE_URL)
            records.append(record)
        except FetchError as e:
            stats["failed_pages"] += 1
            print(f"SKIPPED — {url}: {e}")

    print(f"detail_pages={len(records)}")
    return records


# ---------- Clean, validate, store ----------

def normalize_price(price_text: str) -> float:
    """Turn '£51.77' into 51.77."""
    cleaned = re.sub(r"[^\d.]", "", price_text)
    return float(cleaned)


def clean_and_validate(raw_records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Normalize, validate, and dedupe raw records by product_url."""
    valid_records = []
    invalid_records = []
    seen_urls = set()

    for raw in raw_records:
        product_url = raw["product_url"]
        if product_url in seen_urls:
            continue
        seen_urls.add(product_url)

        try:
            price_gbp = normalize_price(raw["price_text"])
            candidate = {**raw, "price_gbp": price_gbp}
            book = Book(**candidate)
            valid_records.append(json.loads(book.model_dump_json()))
        except (ValidationError, ValueError) as e:
            invalid_records.append({"record": raw, "reason": str(e)})

    return valid_records, invalid_records

def hash_record(record: dict) -> str:
    """Stable hash of a record's content (excluding fetched_at, which always changes)."""
    stable_fields = {k: v for k, v in record.items() if k != "fetched_at"}
    payload = json.dumps(stable_fields, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def detect_changes(valid_records: list[dict]) -> dict:
    """Compare current records against the previous run's hash snapshot."""
    hashes_path = Path("output") / "record-hashes.json"

    current_hashes = {
        record["product_url"]: hash_record(record) for record in valid_records
    }

    if hashes_path.exists():
        previous_hashes = json.loads(hashes_path.read_text(encoding="utf-8"))
    else:
        previous_hashes = {}

    new_urls = [u for u in current_hashes if u not in previous_hashes]
    gone_urls = [u for u in previous_hashes if u not in current_hashes]
    changed_urls = [
        u for u in current_hashes
        if u in previous_hashes and current_hashes[u] != previous_hashes[u]
    ]
    unchanged_urls = [
        u for u in current_hashes
        if u in previous_hashes and current_hashes[u] == previous_hashes[u]
    ]

    hashes_path.write_text(json.dumps(current_hashes, indent=2), encoding="utf-8")

    summary = {
        "new": len(new_urls),
        "changed": len(changed_urls),
        "unchanged": len(unchanged_urls),
        "gone": len(gone_urls),
    }
    print(f"change_detection={summary}")
    return summary

def store_records(valid_records: list[dict], invalid_records: list[dict]):
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    with open(output_dir / "books.json", "w", encoding="utf-8") as f:
        json.dump(valid_records, f, indent=2, ensure_ascii=False)

    with open(output_dir / "errors.json", "w", encoding="utf-8") as f:
        json.dump(invalid_records, f, indent=2, ensure_ascii=False)

    print(f"valid_records={len(valid_records)}")
    print(f"invalid_records={len(invalid_records)}")

def export_csv(valid_records: list[dict]):
    """Export validated records to CSV. Nested/optional fields are flattened to plain strings."""
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)
    csv_path = output_dir / "books.csv"

    fieldnames = [
        "title", "product_url", "price_text", "price_gbp",
        "availability_text", "rating_text", "description",
        "source_page", "fetched_at",
    ]

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for record in valid_records:
            row = dict(record)
            # None -> empty string; CSV has no concept of null
            row["rating_text"] = row["rating_text"] or ""
            row["description"] = row["description"] or ""
            writer.writerow(row)

    print(f"csv_export=output/books.csv ({len(valid_records)} rows)")

# ---------- Report ----------

def write_run_report(start_time, valid_count, invalid_count):
    duration_seconds = round(time.time() - start_time, 2)
    report = {
        "start_time": datetime.fromtimestamp(start_time, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "duration_seconds": duration_seconds,
        "pages_fetched": stats["pages_fetched"],
        "cache_hits": stats["cache_hits"],
        "valid_records": valid_count,
        "invalid_records": invalid_count,
        "failed_pages": stats["failed_pages"],
    }
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)
    with open(output_dir / "run-report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))


# ---------- Main ----------

if __name__ == "__main__":
    start_time = time.time()
    book_urls = discover_catalogue_pages_and_books()
    records = extract_all_books(book_urls)
    valid_records, invalid_records = clean_and_validate(records)
    store_records(valid_records, invalid_records)
    export_csv(valid_records)
    detect_changes(valid_records)
    write_run_report(start_time, len(valid_records), len(invalid_records))