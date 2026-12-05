"""Claude changelog parsing from embedded Flight data, same-day ordering, and refresh guards."""

import copy
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import claude_changelog as changelog

FIXTURE = (Path(__file__).parent / "fixtures/claude_changelog.html").read_text()
SOURCE_ORDER = [
    "changelog-inference-hooks-check-uploaded-files",
    "changelog-standalone-claude-design-closes-december-14",
    "changelog-claude-sonnet-4-5-retired",
    "changelog-claude-api-adds-ramp-limits",
    "changelog-artifacts-for-organizations-with-claude-code-zero-data-reten",
    "changelog-claude-code-settings-by-group",
]


def page(entries):
    """Serialize entries the way the live page embeds them in a Flight push."""
    record = "24:" + json.dumps(["$", "$L27", None, {"title": "Changelog", "posts": entries}])
    return f"<script>self.__next_f.push({json.dumps([1, record + chr(10)])})</script>"


class ClaudeChangelogTests(unittest.TestCase):
    def setUp(self):
        self.entries = changelog.find_entries(FIXTURE)

    def edited(self, index, **changes):
        entries = copy.deepcopy(self.entries)
        entries[index].update(changes)
        return page(entries)

    def publish(self, html):
        with patch.object(changelog, "fetch_page", return_value=html):
            return changelog.main()

    def test_parses_entries_with_stable_ids_canonical_links_and_tags(self):
        posts = changelog.parse_posts(FIXTURE)
        self.assertEqual([post["guid"] for post in posts], SOURCE_ORDER)
        self.assertEqual(posts[1]["link"], "https://claude.com/changelog/claude-design-has-moved-into-claude")
        self.assertEqual(posts[1]["categories"], ["Claude"])
        self.assertEqual(posts[0]["categories"], ["Beta", "Claude"])
        self.assertEqual(posts[2]["categories"][0], "Deprecated")
        self.assertTrue(posts[0]["description"].startswith("File checks, now in beta for Inference hooks"))
        for post in posts:
            self.assertEqual(post["date"].utcoffset(), timedelta(0))
            self.assertEqual(post["date"].time().isoformat(), "00:00:00")

    def test_flight_escaping_is_undone_and_references_rejected(self):
        self.assertEqual(changelog.flight_text("$$20 per month"), "$20 per month")
        self.assertEqual(changelog.flight_text(None), "")
        with self.assertRaisesRegex(ValueError, "Unresolved Flight reference"):
            changelog.flight_text("$L27")
        posts = changelog.parse_posts(self.edited(0, title="$$5 credit for inference hooks"))
        self.assertEqual(posts[0]["title"], "$5 credit for inference hooks")

    def test_publication_keeps_source_order_history_and_ids_and_rejects_bad_refresh(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("utils.get_feeds_dir", return_value=Path(tmp)),
            patch("feed_history.get_feeds_dir", return_value=Path(tmp)),
        ):
            self.assertTrue(self.publish(FIXTURE))
            path = Path(tmp) / "feed_claude_changelog.xml"
            channel = ET.parse(path).find("channel")
            items = channel.findall("item")
            self.assertEqual(channel.findtext("link"), changelog.BLOG_URL)
            self.assertEqual([item.findtext("guid") for item in items], SOURCE_ORDER)
            self.assertEqual(items[3].findtext("pubDate"), "Tue, 10 Nov 2026 00:00:00 +0000")
            self.assertEqual([tag.text for tag in items[0].findall("category")], ["Beta", "Claude"])

            # A renamed slug keeps its GUID; an entry dropped from the listing stays in the archive,
            # after the live entries published on the same day.
            entries = copy.deepcopy(self.entries)
            entries[5]["slug"] = "claude-code-group-settings"
            del entries[3]
            self.assertTrue(self.publish(page(entries)))
            items = ET.parse(path).find("channel").findall("item")
            self.assertEqual(
                [item.findtext("guid") for item in items], [*SOURCE_ORDER[:3], *SOURCE_ORDER[4:], SOURCE_ORDER[3]]
            )
            self.assertTrue(items[4].findtext("link").endswith("/claude-code-group-settings"))

            published = path.read_bytes()
            for bad in (
                "<html><body>redesigned</body></html>",
                page([]),
                self.edited(0, publishedDate="soon"),
                self.edited(2, slug=None),
                self.edited(0, title="$undefined"),
            ):
                with self.subTest(bad=bad[:80]), self.assertRaises(ValueError):
                    self.publish(bad)
                self.assertEqual(path.read_bytes(), published)


if __name__ == "__main__":
    unittest.main()
