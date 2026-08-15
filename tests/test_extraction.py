import sys
from pathlib import Path
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def parse_book_fields(html: str):
    """Mirrors the extraction logic in extract_book_record, minus the network call."""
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
        "price_text": price_text,
        "availability_text": availability_text,
        "rating_text": rating_text,
        "description": description,
    }


def test_missing_description_returns_none():
    html = (FIXTURES_DIR / "missing_description.html").read_text(encoding="utf-8")
    fields = parse_book_fields(html)
    assert fields["title"] == "Test Book No Description"
    assert fields["price_text"] == "£10.00"
    assert fields["rating_text"] == "Four"
    assert fields["description"] is None


def test_whitespace_is_stripped():
    html = (FIXTURES_DIR / "whitespace.html").read_text(encoding="utf-8")
    fields = parse_book_fields(html)
    assert fields["title"] == "Test   Book   With   Whitespace"  # inner spaces preserved, outer stripped
    assert fields["price_text"] == "£12.50"
    assert fields["availability_text"] == "In stock (3 available)"
    assert fields["description"] is not None
    assert not fields["description"].startswith(" ")
    assert not fields["description"].endswith(" ")


if __name__ == "__main__":
    test_missing_description_returns_none()
    test_whitespace_is_stripped()
    print("All fixture tests passed.")