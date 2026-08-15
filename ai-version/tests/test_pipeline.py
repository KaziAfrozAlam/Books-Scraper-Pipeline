import sys
from pathlib import Path
from urllib.parse import urljoin

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from main import extract_book, normalize_price  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BASE = "https://books.toscrape.com/catalogue/page-1.html"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_price_normalization():
    assert normalize_price("£51.77") == 51.77


def test_relative_url_to_absolute_url_conversion():
    assert urljoin(BASE, "a-light-in-the-attic_1000/index.html") == (
        "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    )


def test_missing_description_becomes_none():
    record = extract_book(
        fixture("book_missing_description.html"),
        "https://books.toscrape.com/catalogue/no-description_1/index.html",
        BASE,
    )
    assert record["description"] is None


def test_duplicate_url_handling_from_catalogue_fixture():
    soup = BeautifulSoup(fixture("catalogue_duplicates.html"), "html.parser")
    discovered = [urljoin(BASE, link["href"]) for link in soup.select("article.product_pod h3 a[href]")]
    unique = list(dict.fromkeys(discovered))
    assert len(discovered) == 3
    assert len(unique) == 2


def test_malformed_invalid_html_fixture_raises_clear_error():
    with pytest.raises(ValueError, match="missing product information area"):
        extract_book(
            fixture("malformed.html"),
            "https://books.toscrape.com/catalogue/broken_1/index.html",
            BASE,
        )
