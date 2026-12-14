"""Keep the Vitalik mirror usable by any RSS reader."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import vitalik_blog


class VitalikTests(unittest.TestCase):
    def test_repair_links_without_changing_identity_or_external_hosts(self):
        old = "https://vitalik.ca/general/article.html?lang=en#proof"
        other = "https://vitalik.ca.example.org/post"
        xml = f"""<rss><channel>
          <item><title>Article</title><link>{old}</link><guid>{old}</guid>
            <pubDate>Thu, 01 Jan 2026 00:00:00 GMT</pubDate></item>
          <item><title>External</title><link>{other}</link><guid>external</guid>
            <pubDate>Wed, 31 Dec 2025 00:00:00 GMT</pubDate></item>
        </channel></rss>"""
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("utils.get_feeds_dir", return_value=Path(tmp)),
            patch("feed_history.get_feeds_dir", return_value=Path(tmp)),
            patch.object(vitalik_blog, "fetch_page", side_effect=[xml, xml, "<rss><channel/></rss>"]),
        ):
            path = Path(tmp) / "feed_vitalik.xml"
            vitalik_blog.main()
            first = path.read_bytes()
            channel = ET.fromstring(first).find("channel")
            self.assertEqual(channel.findtext("link"), "https://vitalik.eth.limo/")
            article, external = channel.findall("item")
            self.assertEqual(article.findtext("link"), "https://vitalik.eth.limo/general/article.html?lang=en#proof")
            self.assertEqual(article.findtext("guid"), old)
            self.assertFalse(article.findtext("description"))
            self.assertEqual(article.find("guid").get("isPermaLink"), "false")
            self.assertEqual(external.findtext("link"), other)
            vitalik_blog.main()
            with self.assertRaises(ValueError):
                vitalik_blog.main()
            self.assertEqual(path.read_bytes(), first)
