from __future__ import annotations

import json
import unittest
from datetime import date

import httpx

from aiagent_hotspot.errors import DataSourceError
from aiagent_hotspot.market import (
    MarketDataClient,
    market_symbol,
    normalize_name,
    parse_jsonp,
    parse_money_flow_rows,
    parse_tencent_quotes,
)
from aiagent_hotspot.models import NewsResult


def board_payload(
    rows: list[dict[str, str]],
    *,
    pages: int = 1,
    success: bool = True,
    message: str = "ok",
    code: int = 0,
) -> dict:
    return {
        "success": success,
        "message": message,
        "code": code,
        "result": {"pages": pages, "data": rows} if success else None,
    }


def tencent_line(code: str, name: str, price: str = "10.00", pct: str = "1.50", amount_wan: str = "1000") -> str:
    fields = [""] * 40
    fields[1] = name
    fields[2] = code
    fields[3] = price
    fields[32] = pct
    fields[37] = amount_wan
    return f'v_{market_symbol(code)}="{"~".join(fields)}";'


class PureParserTests(unittest.TestCase):
    def test_market_symbol(self) -> None:
        self.assertEqual(market_symbol("600000"), "sh600000")
        self.assertEqual(market_symbol("688327"), "sh688327")
        self.assertEqual(market_symbol("002212"), "sz002212")
        self.assertEqual(market_symbol("300768"), "sz300768")
        self.assertEqual(market_symbol("920090"), "bj920090")
        self.assertEqual(market_symbol("830799"), "bj830799")

    def test_normalize_name(self) -> None:
        self.assertEqual(normalize_name(" 深桑达Ａ "), "深桑达A")
        self.assertEqual(normalize_name("云从科技-UW"), "云从科技-UW")

    def test_parse_tencent_quotes(self) -> None:
        text = "\n".join(
            [
                tencent_line("002212", "天融信", "8.47", "10.00", "93664"),
                'v_pv_none_match="1";',
                'v_sz000032="51~深桑达Ａ~000032~11.24";',
            ]
        )
        quotes = parse_tencent_quotes(text)
        self.assertEqual(list(quotes), ["002212"])
        quote = quotes["002212"]
        self.assertEqual(quote.name, "天融信")
        self.assertEqual(quote.price, 8.47)
        self.assertEqual(quote.change_pct, 10.0)
        self.assertAlmostEqual(quote.turnover, 936_640_000.0)

    def test_parse_money_flow_rows_by_symbol_and_name(self) -> None:
        payload = [
            {
                "r0_in": "0.0000",
                "r0_out": "5273825.8400",
                "r1_in": "29709298.7000",
                "r1_out": "46567285.9700",
                "name": "云从科技",
                "symbol": "sh688327",
            },
            {
                "r0_in": "10",
                "r0_out": "4",
                "r1_in": "3",
                "r1_out": "1",
                "name": "深桑达Ａ",
            },
        ]
        parsed = parse_money_flow_rows(payload)
        self.assertAlmostEqual(parsed["688327"], -22_131_813.11)
        self.assertNotIn("000032", parsed)
        self.assertEqual(parsed["name:深桑达A"], 8.0)
        self.assertEqual(parsed["name:云从科技"], -22_131_813.11)

    def test_parse_money_flow_single_dict(self) -> None:
        parsed = parse_money_flow_rows(
            {
                "r0_in": "10.5",
                "r0_out": "0.5",
                "r1_in": "2.0",
                "r1_out": "1.0",
                "name": "天融信",
                "symbol": "sz002212",
            }
        )
        self.assertEqual(parsed["002212"], 11.0)

    def test_parse_jsonp(self) -> None:
        self.assertEqual(parse_jsonp('cb({"code":0,"result":{}});'), {"code": 0, "result": {}})
        with self.assertRaises(DataSourceError):
            parse_jsonp("not jsonp")
        with self.assertRaises(DataSourceError):
            parse_jsonp("cb({bad json});")


class MarketClientTestCase(unittest.IsolatedAsyncioTestCase):
    async def make_client(self, handler, **kwargs) -> MarketDataClient:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(http_client.aclose)
        return MarketDataClient(
            retries=kwargs.pop("retries", 0),
            backoff=kwargs.pop("backoff", 0.0),
            http_client=http_client,
            **kwargs,
        )

    async def test_fetch_board_universe_by_code_and_dedup(self) -> None:
        calls: list[dict[str, str]] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "datacenter-web.eastmoney.com")
            calls.append(dict(request.url.params))
            return httpx.Response(
                200,
                json=board_payload(
                    [
                        {"BOARD_CODE_BK": "BK0809", "BOARD_NAME": "AI智能体", "SECURITY_CODE": "000032"},
                        {"BOARD_CODE_BK": "BK0809", "BOARD_NAME": "AI智能体", "SECURITY_CODE": "000032"},
                        {"BOARD_CODE_BK": "BK0809", "BOARD_NAME": "AI智能体", "SECURITY_CODE": "002212"},
                        {"BOARD_CODE_BK": "BK0809", "BOARD_NAME": "AI智能体", "SECURITY_CODE": "bad"},
                    ]
                ),
            )

        client = await self.make_client(handler)
        board, codes = await client.fetch_board_universe("BK0809", "AI智能体", ())
        self.assertEqual(board.code, "BK0809")
        self.assertEqual(board.name, "AI智能体")
        self.assertEqual(codes, ["000032", "002212"])
        self.assertEqual(len(calls), 1)
        self.assertIn('BOARD_CODE_BK="BK0809"', calls[0]["filter"])
        self.assertEqual(calls[0]["pageNumber"], "1")
        self.assertEqual(calls[0]["pageSize"], "500")

    async def test_fetch_board_universe_paginates(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            page = int(request.url.params["pageNumber"])
            rows = [
                {
                    "BOARD_CODE_BK": "BK0809",
                    "BOARD_NAME": "AI智能体",
                    "SECURITY_CODE": "000001" if page == 1 else "000002",
                }
            ]
            return httpx.Response(200, json=board_payload(rows, pages=2))

        client = await self.make_client(handler)
        board, codes = await client.fetch_board_universe("BK0809", "AI智能体")
        self.assertEqual(board.code, "BK0809")
        self.assertEqual(codes, ["000001", "000002"])

    async def test_fetch_board_universe_alias_lookup_and_fallback(self) -> None:
        calls: list[str] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            filter_expr = request.url.params["filter"]
            calls.append(filter_expr)
            if 'BOARD_NAME="不存在"' in filter_expr:
                return httpx.Response(
                    200,
                    json=board_payload([], success=False, message="返回数据为空", code=9201),
                )
            return httpx.Response(
                200,
                json=board_payload(
                    [
                        {
                            "BOARD_CODE_BK": "BK0809",
                            "BOARD_NAME": "AI智能体",
                            "SECURITY_CODE": "002212",
                        }
                    ]
                ),
            )

        client = await self.make_client(handler)
        board, codes = await client.fetch_board_universe(None, "不存在", ("AI智能体",))
        self.assertEqual(board.code, "BK0809")
        self.assertEqual(board.name, "AI智能体")
        self.assertEqual(codes, ["002212"])
        self.assertEqual(len(calls), 2)
        self.assertIn('BOARD_NAME="不存在"', calls[0])
        self.assertIn('BOARD_NAME="AI智能体"', calls[1])

    async def test_fetch_board_universe_code_miss_falls_back_to_name(self) -> None:
        filters: list[str] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            filter_expr = request.url.params["filter"]
            filters.append(filter_expr)
            if "BK9999" in filter_expr:
                return httpx.Response(200, json=board_payload([]))
            return httpx.Response(
                200,
                json=board_payload(
                    [
                        {
                            "BOARD_CODE_BK": "BK0809",
                            "BOARD_NAME": "AI智能体",
                            "SECURITY_CODE": "002212",
                        }
                    ]
                ),
            )

        client = await self.make_client(handler)
        board, codes = await client.fetch_board_universe("BK9999", "AI智能体")
        self.assertEqual(board.code, "BK0809")
        self.assertEqual(codes, ["002212"])
        self.assertEqual(len(filters), 2)

    async def test_fetch_board_universe_not_found(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json=board_payload([], success=False, message="返回数据为空", code=9201)
            )

        client = await self.make_client(handler)
        with self.assertRaises(DataSourceError) as ctx:
            await client.fetch_board_universe("BK9999", "没有这个板块")
        self.assertIn("未找到概念板块", str(ctx.exception))

    async def test_fetch_board_universe_datacenter_error(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=board_payload([], success=False, message="报表配置不存在", code=9501),
            )

        client = await self.make_client(handler)
        with self.assertRaises(DataSourceError) as ctx:
            await client.fetch_board_universe("BK0809", "AI智能体")
        self.assertIn("报表配置不存在", str(ctx.exception))

    async def test_fetch_quotes_batches_50(self) -> None:
        requests_seen: list[str] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "qt.gtimg.cn")
            symbols = request.url.path.split("q=", 1)[1]
            requests_seen.append(symbols)
            codes = [part[2:] for part in symbols.split(",") if part]
            text = "\n".join(
                tencent_line(code, f"股票{code}", pct="2.50", amount_wan="2000")
                for code in codes
            )
            return httpx.Response(200, content=text.encode("gb18030"))

        codes = [f"{index:06d}" for index in range(1, 52)]
        client = await self.make_client(handler)
        quotes = await client.fetch_quotes(codes)
        self.assertEqual(len(quotes), 51)
        self.assertEqual(len(requests_seen), 2)
        self.assertEqual(len(requests_seen[0].split(",")), 50)
        self.assertEqual(quotes["000001"].name, "股票000001")
        self.assertAlmostEqual(quotes["000051"].turnover, 20_000_000.0)

    async def test_fetch_quotes_empty_result_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text='v_pv_none_match="1";')

        client = await self.make_client(handler)
        with self.assertRaises(DataSourceError) as ctx:
            await client.fetch_quotes(["000001"])
        self.assertIn("未返回任何有效行情", str(ctx.exception))

    async def test_fetch_quotes_retries_transport_error(self) -> None:
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.ConnectError("boom", request=request)
            return httpx.Response(
                200, content=tencent_line("000001", "平安银行").encode("gb18030")
            )

        client = await self.make_client(handler, retries=1)
        quotes = await client.fetch_quotes(["000001"])
        self.assertEqual(attempts, 2)
        self.assertIn("000001", quotes)

    async def test_fetch_quotes_does_not_retry_4xx(self) -> None:
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(404, text="not found")

        client = await self.make_client(handler, retries=3)
        with self.assertRaises(DataSourceError):
            await client.fetch_quotes(["000001"])
        self.assertEqual(attempts, 1)

    async def test_fetch_quotes_retries_5xx_then_fails(self) -> None:
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(503, text="unavailable")

        client = await self.make_client(handler, retries=2)
        with self.assertRaises(DataSourceError):
            await client.fetch_quotes(["000001"])
        self.assertEqual(attempts, 3)

    async def test_fetch_fund_flows_matches_symbol_and_name(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "vip.stock.finance.sina.com.cn")
            daima = request.url.params["daima"]
            self.assertEqual(daima, "sh688327,sz000032")
            return httpx.Response(
                200,
                json=[
                    {
                        "r0_in": "0",
                        "r0_out": "5273825.84",
                        "r1_in": "29709298.70",
                        "r1_out": "46567285.97",
                        "name": "云从科技",
                        "symbol": "sh688327",
                    },
                    {
                        "r0_in": "10",
                        "r0_out": "4",
                        "r1_in": "3",
                        "r1_out": "1",
                        "name": "深桑达Ａ",
                    },
                ],
            )

        client = await self.make_client(handler)
        flows = await client.fetch_fund_flows(
            [("688327", "云从科技-UW"), ("000032", "深桑达A")]
        )
        self.assertAlmostEqual(flows["688327"], -22_131_813.11)
        self.assertEqual(flows["000032"], 8.0)

    async def test_fetch_fund_flows_single_row_response(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "r0_in": "10.5",
                    "r0_out": "0.5",
                    "r1_in": "2.0",
                    "r1_out": "1.0",
                    "name": "天融信",
                    "symbol": "sz002212",
                },
            )

        client = await self.make_client(handler)
        flows = await client.fetch_fund_flows([("002212", "天融信")])
        self.assertEqual(flows, {"002212": 11.0})

    async def test_fetch_fund_flows_retries_non_json_response(self) -> None:
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(200, text="<html>rate limited</html>")
            return httpx.Response(
                200,
                json=[
                    {
                        "name": "天融信",
                        "symbol": "sz002212",
                        "r0_in": "10",
                        "r0_out": "4",
                        "r1_in": "3",
                        "r1_out": "1",
                    }
                ],
            )

        client = await self.make_client(handler, retries=1)
        flows = await client.fetch_fund_flows([("002212", "天融信")])
        self.assertEqual(attempts, 2)
        self.assertEqual(flows, {"002212": 8.0})

    async def test_fetch_fund_flows_non_json_fails_after_retries(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="<html>blocked</html>")

        client = await self.make_client(handler, retries=1)
        with self.assertRaises(DataSourceError) as ctx:
            await client.fetch_fund_flows([("002212", "天融信")])
        self.assertIn("返回非 JSON", str(ctx.exception))

    async def test_fetch_fund_flows_empty(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("不应发起请求")

        client = await self.make_client(handler)
        self.assertEqual(await client.fetch_fund_flows([]), {})

    async def test_fetch_fund_flows_no_match_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[{"name": "其他股票", "symbol": "sh600000", "r0_in": "1", "r0_out": "0", "r1_in": "1", "r1_out": "0"}])

        client = await self.make_client(handler)
        with self.assertRaises(DataSourceError) as ctx:
            await client.fetch_fund_flows([("002212", "天融信")])
        self.assertIn("未匹配到任何成分股", str(ctx.exception))

    async def test_fetch_news_filters_today_dedups_and_prioritizes_titles(self) -> None:
        seen_params: list[dict] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "search-api-web.eastmoney.com")
            raw_param = json.loads(request.url.params["param"])
            seen_params.append(raw_param)
            self.assertEqual(raw_param["keyword"], "天融信")
            self.assertEqual(raw_param["param"]["cmsArticleWebOld"]["pageSize"], 20)
            payload = {
                "code": 0,
                "msg": "OK",
                "result": {
                    "cmsArticleWebOld": [
                        {
                            "date": "2026-12-25 11:30:00",
                            "title": "市场午评：AI板块活跃",
                            "url": "https://finance.eastmoney.com/a/1.html",
                            "mediaName": "财联社",
                        },
                        {
                            "date": "2026-12-25 10:00:00",
                            "title": "天融信龙虎榜数据",
                            "url": "https://finance.eastmoney.com/a/3.html",
                            "mediaName": "证券时报网",
                        },
                        {
                            "date": "2026-12-25 09:00:00",
                            "title": "天融信涨停 &amp; 封单",
                            "url": "https://finance.eastmoney.com/a/2.html",
                            "mediaName": "证券时报网",
                        },
                        {
                            "date": "2026-12-25 10:05:00",
                            "title": "天融信重复文章",
                            "url": "https://finance.eastmoney.com/a/3.html",
                            "mediaName": "重复来源",
                        },
                        {
                            "date": "2026-12-24 23:59:59",
                            "title": "天融信昨日新闻",
                            "url": "https://finance.eastmoney.com/a/old.html",
                            "mediaName": "旧闻",
                        },
                    ]
                },
            }
            return httpx.Response(
                200, text="cb(" + json.dumps(payload, ensure_ascii=False) + ");"
            )

        client = await self.make_client(handler)
        result = await client.fetch_news("天融信", date(2026, 12, 25), page_size=20, max_links=2)
        self.assertIsInstance(result, NewsResult)
        self.assertEqual(result.mention_count, 3)
        self.assertEqual(
            [article.url for article in result.articles],
            [
                "https://finance.eastmoney.com/a/3.html",
                "https://finance.eastmoney.com/a/2.html",
            ],
        )
        self.assertEqual(result.articles[1].title, "天融信涨停 & 封单")
        self.assertEqual(len(seen_params), 1)

    async def test_fetch_news_no_today_articles(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            payload = {
                "code": 0,
                "result": {
                    "cmsArticleWebOld": [
                        {
                            "date": "2026-12-24 10:00:00",
                            "title": "昨日新闻",
                            "url": "https://finance.eastmoney.com/a/old.html",
                            "mediaName": "财联社",
                        }
                    ]
                },
            }
            return httpx.Response(
                200, text="cb(" + json.dumps(payload, ensure_ascii=False) + ");"
            )

        client = await self.make_client(handler)
        result = await client.fetch_news("天融信", date(2026, 12, 25), max_links=2)
        self.assertEqual(result.mention_count, 0)
        self.assertEqual(result.articles, ())

    async def test_fetch_news_error_payload(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text='cb({"code":-1,"msg":"搜索失败"});')

        client = await self.make_client(handler)
        with self.assertRaises(DataSourceError) as ctx:
            await client.fetch_news("天融信", date(2026, 12, 25))
        self.assertIn("搜索失败", str(ctx.exception))

    async def test_fetch_news_batch_degrades_single_failure(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raw_param = json.loads(request.url.params["param"])
            if raw_param["keyword"] == "坏股票":
                return httpx.Response(500, text="server error")
            payload = {
                "code": 0,
                "result": {
                    "cmsArticleWebOld": [
                        {
                            "date": "2026-12-25 09:30:00",
                            "title": "好股票发布公告",
                            "url": "https://finance.eastmoney.com/a/good.html",
                            "mediaName": "证券时报网",
                        }
                    ]
                },
            }
            return httpx.Response(
                200, text="cb(" + json.dumps(payload, ensure_ascii=False) + ");"
            )

        client = await self.make_client(handler, news_concurrency=2)
        with self.assertLogs("aiagent_hotspot.market", level="WARNING") as logs:
            result = await client.fetch_news_batch(
                [("000001", "坏股票"), ("000002", "好股票")],
                date(2026, 12, 25),
                page_size=10,
                max_links=1,
            )
        self.assertEqual(result["000001"], NewsResult())
        self.assertEqual(result["000002"].mention_count, 1)
        self.assertEqual(result["000002"].articles[0].title, "好股票发布公告")
        self.assertTrue(any("坏股票" in line for line in logs.output))

    async def test_fetch_news_batch_empty(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("不应发起请求")

        client = await self.make_client(handler)
        self.assertEqual(await client.fetch_news_batch([], date(2026, 12, 25)), {})


if __name__ == "__main__":
    unittest.main()
