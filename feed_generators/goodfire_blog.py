"""Generate an RSS feed for Goodfire's research listing.

https://www.goodfire.ai/research

Read the current embedded research listing or the older static cards.
Preserve published subscriber identities when article URLs move.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from urllib.parse import urljoin, urlsplit

import pytz
from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator

from feed_history import merge_feed_history
from utils import (
    fetch_page,
    save_rss_feed,
    setup_feed_links,
    setup_logging,
    sort_posts_for_feed,
)

logger = setup_logging()

BASE_URL = "https://www.goodfire.ai"
FEED_NAME = "goodfire"
BLOG_URL = f"{BASE_URL}/research"
FEED_TITLE = "Goodfire - Research"
FEED_DESCRIPTION = "Research updates from Goodfire"
AUTHOR = "Goodfire"

# Dates render as "July 7, 2026".
_DATE_RE = re.compile(r"\b[A-Z][a-z]+ \d{1,2}, \d{4}\b")

DATE_FORMATS = [
    "%B %d, %Y",  # January 15, 2024
    "%b %d, %Y",  # Jan 15, 2024
    "%d %B %Y",  # 15 January 2024
    "%d %b %Y",  # 15 Jan 2024
    "%Y-%m-%d",  # 2024-01-15
    "%B %Y",  # January 2024
]


def parse_date(date_text):
    """Parse a date string into a UTC datetime, or ``None`` if unparseable."""
    if not date_text:
        return None
    text = date_text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=pytz.UTC)
        except ValueError:
            continue
    logger.warning(f"Could not parse date: {date_text!r}")
    return None


def parse(html_content):
    """Read embedded research records, falling back only to older card layouts.

    How:
    1. Prefer the public gf-posts listing when present, validating every record.
    2. Otherwise parse the previous static cards with their source dates.
    3. Reject malformed entries before any feed can be saved.
    """
    soup = BeautifulSoup(html_content, "html.parser")
    listing = soup.select_one('script#gf-posts[type="application/json"]')
    if listing is not None:
        return parse_embedded_listing(json.loads(listing.get_text()))
    articles = []
    seen = set()

    for card in soup.select("a.index-item, div.blog-c-item"):
        anchor = card if card.name == "a" else card.find("a", href=lambda h: h and h.startswith("/research/"))
        if not anchor or not anchor.get("href", "").startswith("/research/"):
            raise ValueError("Research card has no article link")
        heading = card.find(["h2", "h3"])
        if not heading:
            raise ValueError("Research card has no heading")

        link = BASE_URL + anchor["href"]
        if link in seen:
            continue

        title = heading.get_text(" ", strip=True)
        if not title:
            raise ValueError("Research card has an empty title")

        text = card.get_text(" ", strip=True)
        match = _DATE_RE.search(text)
        date = parse_date(match.group(0)) if match else None
        if date is None:
            raise ValueError(f"No parseable date for {link}")

        # Category tag is the card's summary here; description block is absent.
        categories = card.select('[fs-list-field="category"], .tag-tile')
        description = ", ".join(tag.get_text(" ", strip=True) for tag in categories) or title

        seen.add(link)
        articles.append({"title": title, "link": link, "description": description, "date": date})

    return articles


def parse_embedded_listing(records):
    """Validate research entries from Goodfire's public page data.

    How:
    1. Validate the listing and filter explicitly identified blog entries.
    2. Read titles, dates, summaries, and internal or external research links.
    3. Reject missing fields or duplicate links rather than publish a partial feed.
    """
    if not isinstance(records, list):
        raise ValueError("Goodfire listing must be a list")
    articles = []
    seen = set()
    for post in records:
        if not isinstance(post, dict) or post.get("kind") not in {"research", "blog"}:
            raise ValueError("Goodfire listing has an invalid record kind")
        if post["kind"] == "blog":
            continue
        for field in ("title", "href", "date"):
            if not isinstance(post.get(field), str) or not post[field].strip():
                raise ValueError(f"Research record has no {field}")
        href = post["href"].strip()
        link = urljoin("https://www.goodfire.com", href)
        url = urlsplit(link)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
            raise ValueError("Research record has an invalid link")
        if not href.startswith(("/research/", "https://", "http://")):
            raise ValueError("Research record has an invalid article path")
        date = datetime.strptime(post["date"], "%Y-%m-%d").replace(tzinfo=pytz.UTC)
        title = post["title"].strip()
        summary = post.get("summary") or title
        if not isinstance(summary, str) or link in seen:
            raise ValueError("Research record has an invalid summary or duplicate link")
        seen.add(link)
        articles.append({"title": title, "link": link, "description": summary.strip() or title, "date": date})
    return articles


def generate_rss_feed(articles):
    fg = FeedGenerator()
    fg.title(FEED_TITLE)
    fg.description(FEED_DESCRIPTION)
    fg.language("en")
    fg.author({"name": AUTHOR})
    setup_feed_links(fg, blog_url=BLOG_URL, feed_name=FEED_NAME)

    for post in sort_posts_for_feed(articles):
        fe = fg.add_entry()
        fe.title(post["title"])
        fe.description(post.get("description") or post["title"])
        fe.link(href=post["link"])
        fe.published(post["date"])
        fe.id(post.get("guid") or post["link"])

    return fg


def main():
    parser = argparse.ArgumentParser(description=f"Generate the {FEED_TITLE} RSS feed")
    parser.add_argument("html_file", nargs="?", help="Optional local HTML file to parse instead of fetching")
    args = parser.parse_args()

    try:
        if args.html_file:
            logger.info(f"Reading local HTML file: {args.html_file}")
            with open(args.html_file, encoding="utf-8") as f:
                html_content = f.read()
        else:
            html_content = fetch_page(BLOG_URL, encoding="utf-8")

        articles = parse(html_content)

        if not articles:
            logger.warning("No articles found - skipping feed update to avoid overwriting with empty feed")
            return False

        articles = merge_feed_history(articles, FEED_NAME, match_titles=True)
        fg = generate_rss_feed(articles)
        save_rss_feed(fg, FEED_NAME)
        logger.info(f"Generated {FEED_NAME} feed with {len(articles)} articles")
        return True

    except Exception as e:
        logger.error(f"Failed to generate {FEED_NAME} feed: {e!s}")
        return False


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
