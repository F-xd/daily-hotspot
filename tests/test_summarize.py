from __future__ import annotations

import itertools
import unittest

from aiagent_hotspot.summarize import (
    MAX_SUMMARY_CHARS,
    build_summary,
    format_change_phrase,
    format_cny,
    format_flow_phrase,
)


class FormatTests(unittest.TestCase):
    def test_format_cny(self) -> None:
        self.assertEqual(format_cny(0), "0元")
        self.assertEqual(format_cny(12_345), "1.23万")
        self.assertEqual(format_cny(936_637_880), "9.37亿")
        self.assertEqual(format_cny(-163_598_693), "1.64亿")

    def test_change_and_flow_phrases(self) -> None:
        self.assertEqual(format_change_phrase(10.0), "涨10.00%")
        self.assertEqual(format_change_phrase(-3.74), "跌3.74%")
        self.assertEqual(format_change_phrase(0.0), "平盘")
        self.assertEqual(format_change_phrase(0.004), "平盘")
        self.assertEqual(format_flow_phrase(163_598_693), "主力净流入1.64亿")
        self.assertEqual(format_flow_phrase(-203_000_000), "主力净流出2.03亿")
        self.assertEqual(format_flow_phrase(0), "主力持平")


class SummaryTests(unittest.TestCase):
    def test_typical_summary(self) -> None:
        summary = build_summary(
            board_name="AI智能体",
            change_pct=10.0,
            turnover=936_637_880,
            net_inflow=163_598_693,
            news_mentions=46,
        )
        self.assertEqual(
            summary,
            "AI智能体热股：涨10.00%，成交9.37亿，主力净流入1.64亿，当日新闻46条。",
        )
        self.assertLess(len(summary), MAX_SUMMARY_CHARS)

    def test_negative_flow_and_no_news(self) -> None:
        summary = build_summary(
            board_name="AI智能体",
            change_pct=-3.74,
            turnover=3_049_000_000,
            net_inflow=-203_000_000,
            news_mentions=0,
        )
        self.assertIn("跌3.74%", summary)
        self.assertIn("净流出2.03亿", summary)
        self.assertIn("当日暂无新闻", summary)
        self.assertLess(len(summary), MAX_SUMMARY_CHARS)

    def test_flat_and_zero(self) -> None:
        summary = build_summary(
            board_name="AI智能体",
            change_pct=0.0,
            turnover=0,
            net_inflow=0,
            news_mentions=0,
        )
        self.assertIn("平盘", summary)
        self.assertIn("主力持平", summary)
        self.assertLess(len(summary), MAX_SUMMARY_CHARS)

    def test_always_strictly_under_50_chars(self) -> None:
        changes = [-20.0, -10.0, -0.004, 0.0, 0.004, 1.23, 10.0, 20.0, 100.0]
        turnovers = [0.0, 123.0, 10_000.0, 1e8, 9.9e11]
        inflows = [-1e12, -1e8, -1.0, 0.0, 1.0, 1e8, 1e12]
        mentions = [0, 1, 99, 1000]
        boards = ["AI智能体", "人工智能", "AI Agent", "非常非常非常长的概念板块名称测试"]
        for change, turnover, inflow, news, board in itertools.product(
            changes, turnovers, inflows, mentions, boards
        ):
            summary = build_summary(
                board_name=board,
                change_pct=change,
                turnover=turnover,
                net_inflow=inflow,
                news_mentions=news,
            )
            self.assertTrue(summary)
            self.assertLess(
                len(summary),
                MAX_SUMMARY_CHARS,
                msg=f"摘要超长（{len(summary)}）：{summary}",
            )

    def test_custom_limit_respected(self) -> None:
        summary = build_summary(
            board_name="AI智能体",
            change_pct=1.0,
            turnover=1e8,
            net_inflow=1e8,
            news_mentions=3,
            max_chars=30,
        )
        self.assertLess(len(summary), 30)


if __name__ == "__main__":
    unittest.main()
