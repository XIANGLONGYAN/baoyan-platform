import unittest
from unittest.mock import patch

from scripts.search_social import (
    filter_relevant_results,
    is_target_url,
    parse_bing_results,
    parse_bing_rss,
    search_via_bing,
)


class SearchSocialTests(unittest.TestCase):
    def test_domain_match_does_not_accept_substring_spoofing(self):
        self.assertTrue(is_target_url("https://www.zhihu.com/question/1", "zhihu.com"))
        self.assertFalse(is_target_url("https://zhihu.com.evil.example/question/1", "zhihu.com"))
        self.assertFalse(is_target_url("https://evil.example\\@zhihu.com/question/1", "zhihu.com"))
        self.assertFalse(is_target_url("https://evil.example&#92;@zhihu.com/question/1", "zhihu.com"))
        self.assertFalse(is_target_url("https://user@zhihu.com/question/1", "zhihu.com"))
        self.assertFalse(is_target_url("https://evil.example\n@zhihu.com/question/1", "zhihu.com"))
        self.assertFalse(is_target_url("javascript:alert(1)", "zhihu.com"))

    def test_bing_parser_filters_spoofed_domains_and_decodes_entities(self):
        html = """
        <li class="b_algo"><h2><a href="https://www.zhihu.com/question/1">Good &amp; Relevant</a></h2><p>A &amp; B</p></li>
        <li class="b_algo"><h2><a href="https://zhihu.com.evil.example/question/2">Spoof</a></h2><p>Bad</p></li>
        """
        results = parse_bing_results(html, "zhihu.com")
        self.assertEqual(results, [{
            "title": "Good & Relevant",
            "url": "https://www.zhihu.com/question/1",
            "snippet": "A & B",
        }])

    def test_bing_rss_parser_filters_domains_and_decodes_entities(self):
        xml = b"""<?xml version="1.0" encoding="utf-8"?>
        <rss><channel>
          <item><title>Good &amp; Relevant</title><link>https://www.zhihu.com/question/1</link><description>A &amp;amp; B</description></item>
          <item><title>Spoof</title><link>https://zhihu.com.evil.example/question/2</link><description>Bad</description></item>
        </channel></rss>"""
        self.assertEqual(parse_bing_rss(xml, "zhihu.com"), [{
            "title": "Good & Relevant",
            "url": "https://www.zhihu.com/question/1",
            "snippet": "A & B",
        }])

    def test_bing_rss_does_not_expand_declared_entities(self):
        xml = b'''<!DOCTYPE rss [<!ENTITY injected "expanded-secret">]>
        <rss><channel><item><title>&injected;</title>
        <link>https://www.zhihu.com/question/1</link>
        <description>safe</description></item></channel></rss>'''
        results = parse_bing_rss(xml, "zhihu.com")
        self.assertEqual(len(results), 1)
        self.assertNotIn("expanded-secret", results[0]["title"])

    @patch("scripts.search_social.fetch_public_url")
    def test_bing_search_reuses_pinned_public_fetcher(self, mock_fetch):
        mock_fetch.return_value = {
            "success": True,
            "status": 200,
            "html": "<rss><channel></channel></rss>",
            "error": None,
        }
        self.assertEqual(search_via_bing("张教授", "zhihu.com"), [])
        called_url = mock_fetch.call_args.args[0]
        self.assertTrue(called_url.startswith("https://www.bing.com/search?"))
        self.assertEqual(mock_fetch.call_args.kwargs, {"timeout": 15})

    def test_relevance_filter_rejects_same_domain_noise(self):
        results = [
            {"title": "北京旅游攻略", "url": "https://zhihu.com/a", "snippet": "景点与美食"},
            {"title": "北京大学张教授怎么样", "url": "https://zhihu.com/b", "snippet": "导师评价"},
        ]
        self.assertEqual(
            filter_relevant_results(results, "张教授 北京大学", 5),
            [results[1]],
        )


if __name__ == "__main__":
    unittest.main()
