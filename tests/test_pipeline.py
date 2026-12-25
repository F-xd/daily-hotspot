from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import httpx

from aiagent_hotspot.config import Config
from aiagent_hotspot.errors import ConfigError
from aiagent_hotspot.models import Board, NewsArticle, NewsResult, StockQuote
from aiagent_hotspot.pipeline import collect_report, run_once
from aiagent_hotspot.timeutil import BEIJING_TZ

NOW = datetime(2026, 12, 25, 11, 0, tzinfo=BEIJING_TZ)


def article(title: str, suffix: str, minute: int) -> NewsArticle:
    return NewsArticle(
        title=title,
        url=f"https://finance.eastmoney.com/a/{suffix}.html",
        source="证券时报网",
        published_at=datetime(2026, 12, 25, 9, minute, 0, tzinfo=BEIJING_TZ),
    )


class FakeMarketClient:
    def __init__(self) -> None:
        self.quotes = [
            StockQuote("002212", "天融信", 8.47, 10.0, 1_000_000_000.0),
            StockQuote("603383", "顶点软件", 29.94, 5.13, 500_000_000.0),
            StockQuote("300768", "迪普科技", 18.72, -2.0, 200_000_000.0),
            StockQuote("000032", "深桑达Ａ", 11.24, 1.0, 100_000_000.0),
        ]
        self.flows = {
            "002212": 200_000_000.0,
            "603383": 100_000_000.0,
            "300768": -50_000_000.0,
            "000032": 10_000_000.0,
        }
        self.news = {
            "002212": NewsResult(
                mention_count=3,
                articles=(
                    article("天融信龙虎榜数据", "a3", 30),
                    article("天融信涨停", "a2", 20),
                    article("第三条新闻", "a1", 10),
                ),
            ),
            "603383": NewsResult(
                mention_count=1,
                articles=(article("顶点软件中标公告", "b1", 40),),
            ),
            "300768": NewsResult(),
            "000032": NewsResult(
                mention_count=1,
                articles=(article("深桑达Ａ大宗交易", "c1", 50),),
            ),
        }
        self.closed = False

    async def fetch_board_universe(self, board_code, board_name, aliases=()):
        return Board(code="BK0809", name="AI智能体"), [q.code for q in self.quotes]

    async def fetch_quotes(self, codes):
        return {quote.code: quote for quote in self.quotes if quote.code in codes}

    async def fetch_fund_flows(self, stocks):
        return {
            code: self.flows[code]
            for code, _name in stocks
            if code in self.flows
        }

    async def fetch_news_batch(self, stocks, report_date, *, page_size=100, max_links=2):
        return {code: self.news[code] for code, _name in stocks if code in self.news}

    async def aclose(self) -> None:
        self.closed = True


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)

    def make_config(self, **overrides) -> Config:
        base = Config.from_env(env={})
        return replace(
            base,
            report_dir=Path(self.tmpdir.name),
            **overrides,
        )

    async def test_collect_report_end_to_end(self) -> None:
        fake = FakeMarketClient()
        config = self.make_config(top_n=2, max_news_links=2)
        report = await collect_report(config, now=NOW, client=fake)

        self.assertEqual(report.report_date, NOW.date())
        self.assertEqual(report.generated_at, NOW)
        self.assertEqual(report.board, Board("BK0809", "AI智能体"))
        self.assertEqual(report.constituent_count, 4)
        self.assertEqual([item.rank for item in report.items], [1, 2])
        self.assertEqual([item.code for item in report.items], ["002212", "603383"])

        first, second = report.items
        self.assertGreater(first.score, second.score)
        self.assertGreater(first.score, 0)
        self.assertLess(len(first.summary), 50)
        self.assertLess(len(second.summary), 50)
        self.assertEqual(len(first.news_links), 2)
        self.assertEqual(
            [link.url for link in first.news_links],
            [
                "https://finance.eastmoney.com/a/a3.html",
                "https://finance.eastmoney.com/a/a2.html",
            ],
        )
        self.assertEqual(len(second.news_links), 1)
        self.assertFalse(fake.closed)  # 注入的 client 由调用方管理

    async def test_collect_report_top10_default(self) -> None:
        fake = FakeMarketClient()
        config = self.make_config()
        report = await collect_report(config, now=NOW, client=fake)
        self.assertEqual(config.top_n, 10)
        self.assertEqual(len(report.items), 4)  # 少于 10 只时返回全部

    async def test_run_once_dry_run_saves_json_and_prints_markdown(self) -> None:
        fake = FakeMarketClient()
        config = self.make_config(top_n=2)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exit_code = await run_once(config, dry_run=True, now=NOW, client=fake)
        self.assertEqual(exit_code, 0)
        output = buffer.getvalue()
        self.assertIn("**AI Agent 热度榜 · 2026-12-25**", output)
        self.assertIn("天融信", output)
        self.assertIn("顶点软件", output)
        self.assertNotIn("迪普科技", output)

        saved = Path(self.tmpdir.name) / "2026-12-25-BK0809.json"
        self.assertTrue(saved.exists())
        data = json.loads(saved.read_text(encoding="utf-8"))
        self.assertEqual(data["report_date"], "2026-12-25")
        self.assertEqual(data["board"], {"code": "BK0809", "name": "AI智能体"})
        self.assertEqual(data["constituent_count"], 4)
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["items"][0]["rank"], 1)
        self.assertEqual(data["items"][0]["code"], "002212")
        self.assertEqual(len(data["items"][0]["news_links"]), 2)
        self.assertLess(len(data["items"][0]["summary"]), 50)

    async def test_run_once_without_channels_raises_config_error(self) -> None:
        fake = FakeMarketClient()
        config = self.make_config(top_n=2)
        with self.assertRaises(ConfigError):
            await run_once(config, now=NOW, client=fake)

    async def test_run_once_push_success(self) -> None:
        fake = FakeMarketClient()
        config = self.make_config(
            top_n=2,
            push_channels=("telegram",),
            telegram_bot_token="123:ABC",
            telegram_chat_id="10001",
        )
        payloads: list[dict] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True})

        push_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(push_client.aclose)
        exit_code = await run_once(
            config, now=NOW, client=fake, push_client=push_client
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["chat_id"], "10001")
        self.assertIn("天融信", payloads[0]["text"])
        self.assertFalse(push_client.is_closed)

    async def test_run_once_push_failure_returns_nonzero(self) -> None:
        fake = FakeMarketClient()
        config = self.make_config(
            top_n=2,
            push_channels=("wecom",),
            wecom_webhook="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x",
        )

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"errcode": 93000, "errmsg": "invalid"})

        push_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(push_client.aclose)
        with self.assertLogs("aiagent_hotspot", level="ERROR"):
            exit_code = await run_once(
                config, now=NOW, client=fake, push_client=push_client
            )
        self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
