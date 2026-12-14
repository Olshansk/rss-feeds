"""Mirror Vitalik Buterin's RSS with working links and the publisher's original IDs."""

from urllib.parse import urlsplit

from feed_history import merge_feed_history
from native_rss import generate_feed, parse_rss
from static_pages import fetch_page
from utils import save_rss_feed

BLOG_URL = "https://vitalik.eth.limo/"
FEED_NAME = "vitalik"


def main():
    """Publish the native articles on the current website host.

    How:
    1. Require a valid, nonempty RSS response.
    2. Repair only article links on the former domain, leaving GUIDs intact.
    3. Merge existing history and atomically publish the validated feed.
    """
    posts = parse_rss(fetch_page(BLOG_URL + "feed.xml", encoding="utf-8"))
    for post in posts:
        if post["description"] == post["title"]:
            post["description"] = ""
        url = urlsplit(post["link"])
        if url.scheme in {"https", "http"} and url.netloc == "vitalik.ca":
            post["link"] = url._replace(scheme="https", netloc="vitalik.eth.limo").geturl()

    feed = generate_feed(
        merge_feed_history(posts, FEED_NAME),
        title="Vitalik Buterin's website",
        description="Posts from Vitalik Buterin",
        blog_url=BLOG_URL,
        feed_name=FEED_NAME,
    )
    save_rss_feed(feed, FEED_NAME)


if __name__ == "__main__":
    main()
