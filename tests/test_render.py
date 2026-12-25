from __future__ import annotations

import unittest
from dataclasses import replace

from aiagent_hotspot.render import (
    email_subject,
    render_email_html,
    render_markdown,
    render_plain_text,
    render_telegram_html,
    split_text,
)
from tests.factories import make_article, make_report, with_items


class MarkdownTests(unittest.TestCase):
    def test_markdown_contains_header_stocks_links_and_footer(self) -> None:
        text = render_markdown(make_report())
        self.assertIn("**AI Agent 热度榜 · 2026-12-25**", text)
        self.assertIn("板块：AI智能体（BK0809）｜成分股 202 只", text)
        self.assertIn("权重：成交额 40% · 涨跌幅 30% · 资金净流入 20% · 新闻提及 10%", text)
        self.assertIn("**1. 天融信（002212）｜热度 68.31**", text)
        self.assertIn("摘要：AI智能体热股：涨10.00%，成交9.37亿，主力净流入1.64亿，当日新闻46条。", text)
        self.assertIn("https://finance.eastmoney.com/a/202612253964382427.html", text)
        self.assertIn("**2. 顶点软件（603383）｜热度 52.00**", text)
        self.assertIn("关键新闻：当日暂无相关新闻", text)
        self.assertIn("不构成投资建议", text)

    def test_markdown_escapes_special_characters_and_rejects_bad_urls(self) -> None:
        report = make_report()
        first = replace(
            report.items[0],
            name="测试*股票[1]",
            summary="摘要含*星号*",
            news_links=(
                make_article(
                    title="标题[含]括号*与*星号",
                    url="https://finance.eastmoney.com/a/202612253964382427.html",
                ),
                make_article(title="危险链接", url="javascript:alert(1)"),
            ),
        )
        text = render_markdown(with_items(report, (first,)))
        self.assertNotIn("javascript:", text)
        self.assertIn("测试\\*股票\\[1\\]", text)
        self.assertIn("标题\\[含\\]括号\\*与\\*星号", text)
        self.assertNotIn("危险链接", text)
        self.assertIn("关键新闻：", text)


class HtmlTests(unittest.TestCase):
    def test_telegram_html(self) -> None:
        text = render_telegram_html(make_report())
        self.assertIn("<b>AI Agent 热度榜 · 2026-12-25</b>", text)
        self.assertIn("<b>1. 天融信（002212）｜热度 68.31</b>", text)
        self.assertIn('<a href="https://finance.eastmoney.com/a/202612253964382427.html"', text)
        self.assertIn("当日暂无相关新闻", text)

    def test_html_escapes_untrusted_fields(self) -> None:
        report = make_report()
        evil = replace(
            report.items[0],
            name="<script>alert(1)</script>",
            summary="<b>摘要</b> & 内容",
            news_links=(
                make_article(
                    title='<img src=x onerror="alert(1)"> & 新闻',
                    url="javascript:alert(1)",
                    source="<i>来源</i>",
                ),
            ),
        )
        report = with_items(report, (evil,))

        telegram = render_telegram_html(report)
        self.assertNotIn("<script>", telegram)
        self.assertNotIn("<img src=x", telegram)
        self.assertNotIn("javascript:", telegram)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", telegram)
        self.assertIn("&lt;b&gt;摘要&lt;/b&gt; &amp; 内容", telegram)

        html_body = render_email_html(report)
        self.assertNotIn("<script>", html_body)
        self.assertNotIn("<img src=x", html_body)
        self.assertNotIn("javascript:", html_body)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_body)

    def test_email_html_structure_and_subject(self) -> None:
        report = make_report()
        self.assertEqual(email_subject(report), "AI Agent 热度榜 · 2026-12-25｜Top 2")
        body = render_email_html(report)
        self.assertIn("<!doctype html>", body)
        self.assertIn("天融信", body)
        self.assertIn("顶点软件", body)
        self.assertIn("关键新闻：当日暂无相关新闻", body)
        self.assertIn("不构成投资建议", body)

    def test_plain_text(self) -> None:
        text = render_plain_text(make_report())
        self.assertIn("1. 天融信（002212）｜热度 68.31", text)
        self.assertIn("https://finance.eastmoney.com/a/202612253964382427.html", text)
        self.assertIn("当日暂无相关新闻", text)


class SplitTextTests(unittest.TestCase):
    def test_short_text_is_not_split(self) -> None:
        self.assertEqual(split_text("短文本", max_chars=100), ["短文本"])

    def test_max_bytes_per_chunk_and_content_preserved(self) -> None:
        text = render_markdown(make_report())
        chunks = split_text(text, max_bytes=900)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk.encode("utf-8")), 900)
        joined = "\n".join(chunks)
        self.assertIn("天融信", joined)
        self.assertIn("顶点软件", joined)
        self.assertIn("202612253964382427", joined)
        self.assertIn("不构成投资建议", joined)

    def test_max_chars_per_chunk(self) -> None:
        text = render_telegram_html(make_report())
        chunks = split_text(text, max_chars=700)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 700)
        joined = "\n".join(chunks)
        self.assertIn("天融信", joined)
        self.assertIn("顶点软件", joined)

    def test_both_limits_enforced(self) -> None:
        text = render_markdown(make_report())
        chunks = split_text(text, max_chars=500, max_bytes=1200)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 500)
            self.assertLessEqual(len(chunk.encode("utf-8")), 1200)

    def test_oversized_single_line_is_hard_split(self) -> None:
        line = "超长单行" * 200
        chunks = split_text(line, max_chars=50)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 50 for chunk in chunks))
        self.assertEqual("".join(chunks), line)

    def test_overlong_paragraph_with_newlines(self) -> None:
        paragraph = "\n".join(f"第{i}行内容" + "很长" * 20 for i in range(10))
        chunks = split_text(paragraph, max_chars=80)
        self.assertTrue(all(len(chunk) <= 80 for chunk in chunks))
        joined = "".join(chunks)
        for i in range(10):
            self.assertIn(f"第{i}行内容", joined)

    def test_invalid_limits(self) -> None:
        with self.assertRaises(ValueError):
            split_text("abc")
        with self.assertRaises(ValueError):
            split_text("abc", max_chars=0)
        with self.assertRaises(ValueError):
            split_text("abc", max_bytes=-1)
        with self.assertRaises(ValueError):
            split_text("中文", max_bytes=2)


if __name__ == "__main__":
    unittest.main()
