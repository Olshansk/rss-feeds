#!/usr/bin/env python3
"""Generate a Claude changelog feed from the listing data embedded in its Next.js page.

claude.com/changelog has no official feed. The server-rendered page embeds every entry in its
undocumented Next.js Flight data, so this parser fails loudly whenever that shape changes.
"""

from feedgen.feed import FeedGenerator

from dates import parse_date
from embedded_data import next_objects
from feed_history import merge_feed_history, require_posts
from static_pages import fetch_page
from utils import save_rss_feed, setup_feed_links, setup_logging

logger = setup_logging()
BLOG_URL = "https://claude.com/changelog"
FEED_NAME = "claude_changelog"


def flight_text(value):
    """Undo Flight's "$$" escaping of literal strings; reject unresolved "$" references."""
    if not isinstance(value, str):
        return ""
    if value.startswith("$$"):
        return value[1:]
    if value.startswith("$"):
        raise ValueError(f"Unresolved Flight reference in Claude changelog: {value!r}")
    return value


def find_entries(html):
    """Return the embedded changelog records, newest first, rejecting an empty listing."""
    for obj in next_objects(html):
        entries = obj.get("posts")
        if isinstance(entries, list) and entries and all(isinstance(e, dict) and "publishedDate" in e for e in entries):
            return entries
    raise ValueError("Claude changelog page no longer embeds a posts list")


def parse_posts(html):
    """Convert embedded records into feed posts in the source's newest-first order.

    How:
    1. Require a stable `_id`, title, single-segment slug, and day-precision publication date.
    2. Join the Portable Text summary and tag each entry with its stage and products.
    3. Identify entries by `_id`, which survives slug renames, and link to the canonical entry URL.
    """
    posts = {}
    for entry in find_entries(html):
        identity = flight_text(entry.get("_id")).strip()
        title = flight_text(entry.get("title")).strip()
        slug = flight_text(entry.get("slug")).strip()
        if not identity or not title or not slug or "/" in slug:
            raise ValueError("Claude changelog entry lacks an id, title, or usable slug")
        summary = " ".join(
            flight_text(span.get("text")).strip()
            for block in entry.get("summary") or []
            for span in block.get("children") or []
        ).strip()
        stage = flight_text((entry.get("stage") or {}).get("name"))
        products = [flight_text(tag.get("name")) for tag in entry.get("products") or []]
        categories = [name for name in (stage, *products) if name]
        posts.setdefault(
            identity,
            {
                "title": title,
                "link": f"{BLOG_URL}/{slug}",
                "guid": identity,
                "date": parse_date(flight_text(entry.get("publishedDate"))),
                "description": summary or title,
                "category": categories[0] if categories else "Changelog",
                "categories": categories,
            },
        )
    return require_posts(list(posts.values()))


def order_posts(posts, live_posts):
    """Sort newest day first, keeping the live listing's order among entries on the same day."""
    rank = {post["link"]: index for index, post in enumerate(live_posts)}
    return sorted(posts, key=lambda post: (-post["date"].timestamp(), rank.get(post["link"], len(rank)), post["guid"]))


def generate_feed(posts):
    """Build the feed in the given order; same-day entries keep it because the final date sort is stable."""
    feed = FeedGenerator()
    feed.title("Claude Changelog")
    feed.description("New features and improvements across Claude.")
    feed.language("en")
    setup_feed_links(feed, BLOG_URL, FEED_NAME)
    for post in posts:
        entry = feed.add_entry(order="append")
        entry.title(post["title"])
        entry.link(href=post["link"])
        entry.guid(post["guid"], permalink=False)
        entry.published(post["date"])
        entry.description(post["description"])
        for category in post["categories"]:
            entry.category(term=category)
    return feed


def main():
    """Fetch the changelog, retain published history, and atomically publish the feed."""
    live_posts = parse_posts(fetch_page(BLOG_URL))
    posts = order_posts(merge_feed_history(live_posts, FEED_NAME), live_posts)
    save_rss_feed(generate_feed(posts), FEED_NAME)
    logger.info("Published %s Claude changelog entries", len(posts))
    return True


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
