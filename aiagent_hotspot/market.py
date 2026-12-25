"""行情数据源客户端。

数据来源（均为公开接口，无需 API Key）：
- 概念板块成分股：东方财富数据中心 RPT_BOARD_CONSTITUENT
- 实时行情（名称、现价、涨跌幅、成交额）：腾讯行情批量接口
- 主力净流入（超大单 + 大单净额）：新浪资金流批量接口
- 当日新闻：东方财富站内搜索
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import unicodedata
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import httpx

from .errors import DataSourceError
from .models import Board, NewsArticle, NewsResult, StockQuote
from .timeutil import BEIJING_TZ

logger = logging.getLogger(__name__)

DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q="
SINA_MONEY_FLOW_URL = (
    "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
    "MoneyFlow.ssi_ssfx_flzjtj"
)
EASTMONEY_SEARCH_URL = "https://search-api-web.eastmoney.com/search/jsonp"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_DATACENTER_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://data.eastmoney.com/",
}
_TENCENT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://gu.qq.com/",
}
_SINA_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://finance.sina.com.cn/",
}
_NEWS_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://so.eastmoney.com/",
}

BATCH_SIZE = 50
BOARD_PAGE_SIZE = 500
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_TENCENT_LINE_RE = re.compile(r'v_([A-Za-z0-9_]+)="([^"]*)"')


def _chunks(items: Sequence[Any], size: int) -> list[list[Any]]:
    return [list(items[index : index + size]) for index in range(0, len(items), size)]


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def normalize_name(value: Any) -> str:
    """统一全角/半角与空白，用于跨数据源按证券简称匹配。"""
    normalized = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", "", normalized).upper()


def market_symbol(code: str) -> str:
    """6 位 A 股代码转腾讯/新浪前缀：6 沪、0/3 深、4/8/9 北交所。"""
    if code.startswith("6"):
        return f"sh{code}"
    if code.startswith(("4", "8", "9")):
        return f"bj{code}"
    return f"sz{code}"


def parse_tencent_quotes(text: str) -> dict[str, StockQuote]:
    """解析腾讯批量行情文本。

    字段位置：1 名称、2 代码、3 现价、32 涨跌幅(%)、37 成交额(万元)。
    """
    quotes: dict[str, StockQuote] = {}
    for _symbol, body in _TENCENT_LINE_RE.findall(text):
        fields = body.split("~")
        if len(fields) <= 37:
            continue
        code = fields[2].strip()
        if len(code) != 6 or not code.isdigit():
            continue
        name = fields[1].strip() or code
        quotes[code] = StockQuote(
            code=code,
            name=name,
            price=_to_float(fields[3]),
            change_pct=_to_float(fields[32]),
            turnover=_to_float(fields[37]) * 10_000.0,
        )
    return quotes


def parse_money_flow_rows(payload: Any) -> dict[str, float]:
    """解析新浪资金流响应。

    返回以 6 位代码为键、同时以 "name:规范化简称" 为兜底键的字典，值为
    主力净流入(元)。主力净流入 = 超大单净额 + 大单净额，即 r0_net + r1_net。
    """
    rows = payload if isinstance(payload, list) else [payload]
    result: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        super_large_net = _to_float(row.get("r0_in")) - _to_float(row.get("r0_out"))
        large_net = _to_float(row.get("r1_in")) - _to_float(row.get("r1_out"))
        main_net = super_large_net + large_net

        symbol = str(row.get("symbol") or "").strip().lower()
        code = symbol[-6:] if len(symbol) >= 6 and symbol[-6:].isdigit() else ""
        if code:
            result[code] = main_net
        name_key = normalize_name(row.get("name"))
        if name_key:
            result.setdefault(f"name:{name_key}", main_net)
    return result


def parse_jsonp(text: str) -> Any:
    """解析 JSONP：callback({...});"""
    text = text.strip()
    start = text.find("(")
    end = text.rfind(")")
    if start == -1 or end <= start:
        raise DataSourceError("东方财富新闻接口返回格式异常（非 JSONP）")
    try:
        return json.loads(text[start + 1 : end])
    except json.JSONDecodeError as exc:
        raise DataSourceError(f"东方财富新闻接口返回 JSON 解析失败：{exc}") from exc


class MarketDataClient:
    """聚合板块、行情、资金流和新闻的异步客户端。"""

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        retries: int = 2,
        backoff: float = 0.5,
        news_concurrency: int = 8,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._timeout = timeout
        self._retries = max(0, retries)
        self._backoff = max(0.0, backoff)
        self._news_concurrency = max(1, news_concurrency)
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
        )

    async def __aenter__(self) -> "MarketDataClient":
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        last_error = "未知错误"
        for attempt in range(self._retries + 1):
            try:
                response = await self._client.get(url, params=params, headers=headers)
            except httpx.HTTPError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code < 400:
                    return response
                snippet = response.text[:120].replace("\n", " ")
                if response.status_code not in _RETRYABLE_STATUS:
                    raise DataSourceError(f"HTTP {response.status_code}：{snippet}")
                last_error = f"HTTP {response.status_code}：{snippet}"
            if attempt < self._retries and self._backoff > 0:
                await asyncio.sleep(self._backoff * (2**attempt))
        raise DataSourceError(f"请求失败（已重试 {self._retries} 次）：{last_error}")

    # ------------------------------------------------------------------ 板块
    async def _fetch_board_page(
        self, filter_expr: str, page_number: int
    ) -> tuple[list[dict[str, Any]], int]:
        response = await self._get(
            DATACENTER_URL,
            params={
                "reportName": "RPT_BOARD_CONSTITUENT",
                "columns": "BOARD_CODE_BK,BOARD_NAME,SECURITY_CODE,SECUCODE,IS_VALID",
                "pageNumber": page_number,
                "pageSize": BOARD_PAGE_SIZE,
                "filter": filter_expr,
            },
            headers=_DATACENTER_HEADERS,
        )
        try:
            payload = response.json()
        except ValueError as exc:
            raise DataSourceError("东方财富板块接口返回非 JSON") from exc
        if not isinstance(payload, dict):
            raise DataSourceError("东方财富板块接口返回结构异常")
        if not payload.get("success"):
            message = str(payload.get("message") or "未知错误")
            if payload.get("code") == 9201 or "为空" in message:
                return [], 0
            raise DataSourceError(f"东方财富板块接口错误：{message}")
        result = payload.get("result") or {}
        rows = result.get("data") or []
        pages = int(result.get("pages") or 0)
        if not isinstance(rows, list):
            raise DataSourceError("东方财富板块成分股数据格式异常")
        return rows, pages

    async def fetch_board_universe(
        self,
        board_code: str | None,
        board_name: str,
        aliases: Sequence[str] = (),
    ) -> tuple[Board, list[str]]:
        """返回板块信息与去重后的成分股代码列表。

        优先使用配置的板块代码（默认 BK0809，仅 1 次请求）；代码为空或
        查询不到时，按板块名称别名精确查找（如 AI智能体 / AI Agent）。
        """
        filters: list[str] = []
        if board_code:
            code = str(board_code).replace('"', "").strip()
            filters.append(f'(BOARD_CODE_BK="{code}")(IS_VALID="1")')

        seen_names: set[str] = set()
        for alias in (board_name, *aliases):
            clean = str(alias or "").replace('"', "").strip()
            if not clean or clean in seen_names:
                continue
            seen_names.add(clean)
            filters.append(f'(BOARD_NAME="{clean}")(IS_VALID="1")')

        for filter_expr in filters:
            rows, pages = await self._fetch_board_page(filter_expr, 1)
            if not rows:
                continue
            board = Board(
                code=str(rows[0].get("BOARD_CODE_BK") or board_code or ""),
                name=str(rows[0].get("BOARD_NAME") or board_name),
            )
            all_rows = list(rows)
            for page in range(2, pages + 1):
                more_rows, _ = await self._fetch_board_page(filter_expr, page)
                all_rows.extend(more_rows)

            codes: list[str] = []
            seen_codes: set[str] = set()
            for row in all_rows:
                code = str(row.get("SECURITY_CODE") or "").strip()
                if len(code) == 6 and code.isdigit() and code not in seen_codes:
                    seen_codes.add(code)
                    codes.append(code)
            if not codes:
                raise DataSourceError(f"板块 {board.name}（{board.code}）没有有效成分股")
            return board, codes

        raise DataSourceError(
            f"未找到概念板块（code={board_code!r}, name={board_name!r}）；"
            "请检查 CONCEPT_BOARD_CODE / CONCEPT_BOARD_NAME。"
        )

    # ------------------------------------------------------------------ 行情
    async def fetch_quotes(self, codes: Sequence[str]) -> dict[str, StockQuote]:
        unique_codes = list(dict.fromkeys(codes))
        if not unique_codes:
            return {}

        async def fetch_batch(batch: list[str]) -> dict[str, StockQuote]:
            symbols = ",".join(market_symbol(code) for code in batch)
            response = await self._get(
                TENCENT_QUOTE_URL + symbols, headers=_TENCENT_HEADERS
            )
            text = response.content.decode("gb18030", errors="replace")
            return parse_tencent_quotes(text)

        batches = _chunks(unique_codes, BATCH_SIZE)
        results = await asyncio.gather(*(fetch_batch(batch) for batch in batches))
        quotes: dict[str, StockQuote] = {}
        for partial in results:
            quotes.update(partial)
        if not quotes:
            raise DataSourceError("腾讯行情接口未返回任何有效行情")
        return quotes

    # ---------------------------------------------------------------- 资金流
    async def fetch_fund_flows(
        self, stocks: Sequence[tuple[str, str]]
    ) -> dict[str, float]:
        """返回 {股票代码: 主力净流入(元)}；优先按代码匹配，简称作为兜底。"""
        if not stocks:
            return {}

        async def fetch_batch(batch: list[tuple[str, str]]) -> dict[str, float]:
            symbols = ",".join(market_symbol(code) for code, _name in batch)
            last_error = ""
            # 新浪批量接口对高并发较敏感，顺序请求；非 JSON 响应（限流页）再重试。
            for attempt in range(self._retries + 1):
                response = await self._get(
                    SINA_MONEY_FLOW_URL,
                    params={"daima": symbols},
                    headers=_SINA_HEADERS,
                )
                try:
                    payload = response.json()
                except ValueError:
                    last_error = response.text[:80].replace("\n", " ")
                    if attempt < self._retries and self._backoff > 0:
                        await asyncio.sleep(self._backoff * (2**attempt))
                    continue
                return parse_money_flow_rows(payload)
            raise DataSourceError(f"新浪资金流接口返回非 JSON：{last_error}")

        by_key: dict[str, float] = {}
        for batch in _chunks(list(stocks), BATCH_SIZE):
            by_key.update(await fetch_batch(batch))

        flows: dict[str, float] = {}
        for code, name in stocks:
            if code in by_key:
                flows[code] = by_key[code]
                continue
            name_key = f"name:{normalize_name(name)}"
            if name_key in by_key:
                flows[code] = by_key[name_key]
        if not flows:
            raise DataSourceError("新浪资金流接口未匹配到任何成分股")
        return flows

    # ------------------------------------------------------------------ 新闻
    async def fetch_news(
        self,
        stock_name: str,
        report_date: date,
        *,
        page_size: int = 100,
        max_links: int = 2,
    ) -> NewsResult:
        search_param = {
            "uid": "",
            "keyword": stock_name,
            "type": ["cmsArticleWebOld"],
            "client": "web",
            "clientType": "web",
            "clientVersion": "curr",
            "param": {
                "cmsArticleWebOld": {
                    "searchScope": "default",
                    "sort": "time",
                    "pageIndex": 1,
                    "pageSize": page_size,
                    "preTag": "",
                    "postTag": "",
                }
            },
        }
        response = await self._get(
            EASTMONEY_SEARCH_URL,
            params={
                "cb": "cb",
                "param": json.dumps(search_param, ensure_ascii=False, separators=(",", ":")),
            },
            headers=_NEWS_HEADERS,
        )
        payload = parse_jsonp(response.text)
        if not isinstance(payload, dict):
            raise DataSourceError("东方财富新闻搜索返回结构异常")
        if payload.get("code") not in (0, "0"):
            raise DataSourceError(
                f"东方财富新闻搜索失败：{payload.get('msg') or payload.get('bizMsg') or '未知错误'}"
            )

        raw_articles = (payload.get("result") or {}).get("cmsArticleWebOld") or []
        today_articles: list[NewsArticle] = []
        seen_urls: set[str] = set()
        for item in raw_articles:
            if not isinstance(item, dict):
                continue
            published_at = _parse_news_datetime(item.get("date"))
            if published_at is None or published_at.date() != report_date:
                continue
            url = str(item.get("url") or "").strip()
            title = html.unescape(str(item.get("title") or "")).strip()
            if not url or not title or url in seen_urls:
                continue
            seen_urls.add(url)
            today_articles.append(
                NewsArticle(
                    title=title,
                    url=url,
                    source=str(item.get("mediaName") or "").strip(),
                    published_at=published_at,
                )
            )

        stock_key = normalize_name(stock_name)

        def link_priority(article: NewsArticle) -> tuple[int, float]:
            title_mentions = bool(stock_key and stock_key in normalize_name(article.title))
            return (0 if title_mentions else 1, -article.published_at.timestamp())

        key_articles = tuple(
            sorted(today_articles, key=link_priority)[: max(0, max_links)]
        )
        return NewsResult(mention_count=len(today_articles), articles=key_articles)

    async def fetch_news_batch(
        self,
        stocks: Sequence[tuple[str, str]],
        report_date: date,
        *,
        page_size: int = 100,
        max_links: int = 2,
    ) -> dict[str, NewsResult]:
        """并发抓取新闻；单只股票失败时降级为 0 条，不阻塞整份报告。"""
        if not stocks:
            return {}
        semaphore = asyncio.Semaphore(self._news_concurrency)

        async def fetch_one(code: str, name: str) -> tuple[str, NewsResult]:
            async with semaphore:
                try:
                    result = await self.fetch_news(
                        name, report_date, page_size=page_size, max_links=max_links
                    )
                    return code, result
                except Exception as exc:  # noqa: BLE001 - 单票新闻失败需要降级
                    logger.warning("抓取 %s(%s) 新闻失败：%s", name, code, exc)
                    return code, NewsResult()

        pairs = await asyncio.gather(*(fetch_one(code, name) for code, name in stocks))
        return dict(pairs)


def _parse_news_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING_TZ)
    except ValueError:
        return None
