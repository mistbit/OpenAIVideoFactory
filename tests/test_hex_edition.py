import tempfile
import unittest
from datetime import date
from pathlib import Path

from hexnews import issue_brief, selection_page

DAY = date(2026, 12, 3)
URL = "https://hex2077.dev/docs/2026-12/2026-12-03/"


class HexEditionTest(unittest.TestCase):
    def test_all_topics_in_source_order_and_all_citations(self):
        groups = []
        for group in range(3):
            rows = []
            for index in range(group * 10, group * 10 + 10):
                links = (
                    (
                        '<a href="https://x.com/test/status/2127922680372633952">原帖</a>'
                        '<a href="https://example.org/second">补充</a>'
                    )
                    if index % 2 == 0
                    else ""
                )
                rows.append(
                    f"<li><p><strong>选题 {index}</strong>。据作者报告，结果仍待复核。{links}</p></li>"
                )
            groups.append(f"<h3>栏目 {group}</h3><ol>{''.join(rows)}</ol>")
        page = f'<link rel="canonical" href="{URL}"><h2>日报</h2>' + "".join(groups)
        brief = issue_brief(page.encode(), DAY)
        self.assertEqual(
            [s.topic for s in brief.stories], [f"选题 {i}" for i in range(30)]
        )
        self.assertEqual(len(brief.stories[0].cited_urls), 2)
        self.assertIsNotNone(brief.stories[0].published_at)
        self.assertNotEqual(brief.stories[0].publication_date, DAY)
        self.assertEqual(str(brief.stories[1].url), URL)
        self.assertEqual(brief.stories[1].facts, ["选题 1。据作者报告，结果仍待复核。"])
        with tempfile.TemporaryDirectory() as name:
            selection_page(brief, Path(name))
            html = (Path(name) / "topics.html").read_text()
            self.assertIn("30 条", html)
            self.assertIn("选题 29", html)
            self.assertIn("https://example.org/second", html)

    def test_missing_issue_cannot_be_used_as_daily_news(self):
        for canonical in (URL, "https://hex2077.dev/"):
            page = f'<link rel="canonical" href="{canonical}"><h2>目录</h2><ol><li>其他日期</li></ol>'
            with self.assertRaises(ValueError):
                issue_brief(page.encode(), DAY)
        wrong_day = '<link rel="canonical" href="https://hex2077.dev/"><h3>要闻</h3><ol><li>A</li></ol>'
        with self.assertRaises(ValueError):
            issue_brief(wrong_day.encode(), DAY)
