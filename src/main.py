import time
import requests
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import json
import re
from pydantic import BaseModel, ValidationError, HttpUrl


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
            continue  # idempotency / no duplicates
        seen_urls.add(product_url)

        try:
            price_gbp = normalize_price(raw["price_text"])
            candidate = {**raw, "price_gbp": price_gbp}
            book = Book(**candidate)
            valid_records.append(json.loads(book.model_dump_json()))
        except (ValidationError, ValueError) as e:
            invalid_records.append({
                "record": raw,
                "reason": str(e),
            })

    return valid_records, invalid_records


def store_records(valid_records: list[dict], invalid_records: list[dict]):
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    with open(output_dir / "books.json", "w", encoding="utf-8") as f:
        json.dump(valid_records, f, indent=2, ensure_ascii=False)

    with open(output_dir / "errors.json", "w", encoding="utf-8") as f:
        json.dump(invalid_records, f, indent=2, ensure_ascii=False)

    print(f"valid_records={len(valid_records)}")
    print(f"invalid_records={len(invalid_records)}")

    
USER_AGENT = "FlyRankInternshipA9/1.0 (+https://github.com/KaziAfrozAlam/Books-Scraper-Pipeline)"
TIMEOUT = 10
DELAY_SECONDS = 0.5
MAX_CATALOGUE_PAGES = 3
CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)

BASE_CATALOGUE_URL = "https://books.toscrape.com/catalogue/page-1.html"


def fetch_page(url: str, cache_filename: str) -> str:
    """Fetch a page politely, using a local cache if available."""
    cache_path = CACHE_DIR / cache_filename

    if cache_path.exists():
        html = cache_path.read_text(encoding="utf-8")
        print(f"CACHE HIT — {cache_filename} ({len(html)} bytes)")
        return html

    headers = {"User-Agent": USER_AGENT}
    response = requests.get(url, headers=headers, timeout=TIMEOUT)
    response.encoding = "utf-8"
    time.sleep(DELAY_SECONDS)

    if response.status_code != 200:
        raise RuntimeError(f"Fetch failed: {url} returned {response.status_code}")

    html = response.text
    cache_path.write_text(html, encoding="utf-8")
    print(f"FETCH — {cache_filename} ({len(html)} bytes)")
    return html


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

    unique_urls = list(dict.fromkeys(book_urls))

    print(f"catalogue_pages={page_number}")
    print(f"discovered={len(book_urls)}")
    print(f"unique_urls={len(unique_urls)}")

    return unique_urls


def cache_filename_for_book(product_url: str) -> str:
    """Turn a book URL into a safe, unique cache filename."""
    slug = product_url.rstrip("/").split("/")[-2]  # e.g. "a-light-in-the-attic_1000"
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
    """Extract raw records for every book URL."""
    records = []
    for url in book_urls:
        record = extract_book_record(url, source_page=BASE_CATALOGUE_URL)
        records.append(record)

    print(f"detail_pages={len(records)}")
    return records


if __name__ == "__main__":
    book_urls = discover_catalogue_pages_and_books()
    records = extract_all_books(book_urls)
    valid_records, invalid_records = clean_and_validate(records)
    store_records(valid_records, invalid_records)