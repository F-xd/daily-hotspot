"""日报生成主流程。"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

import httpx

from .config import Config
from .errors import ConfigError
from .market import MarketDataClient
from .models import (
    DailyReport,
    HotStock,
    NewsResult,
    StockMetrics,
    StockQuote,
)
from .notifiers import push_report
from .render import render_markdown
from .scoring import select_top
from .storage import save_report
from .summarize import build_summary
from .timeutil import ensure_beijing, now_beijing

logger = logging.getLogger(__name__)


async def collect_report(
    config: Config,
    *,
    now: datetime | None = None,
    client: MarketDataClient | None = None,
) -> DailyReport:
    """抓取数据、打分、生成摘要，得到当天日报。"""
    current = ensure_beijing(now) if now is not None else now_beijing()
    owns_client = client is None
    data_client = client or MarketDataClient(
        timeout=config.request_timeout,
        retries=config.http_retries,
        backoff=config.http_backoff,
        news_concurrency=config.news_concurrency,
    )
    try:
        board, codes = await data_client.fetch_board_universe(
            config.board_code, config.board_name, config.board_aliases
        )
        logger.info("板块：%s（%s），成分股 %d 只", board.name, board.code, len(codes))

        quotes_map = await data_client.fetch_quotes(codes)
        missing_quotes = [code for code in codes if code not in quotes_map]
        if missing_quotes:
            logger.warning(
                "有 %d 只成分股未获取到行情，按 0 处理：%s",
                len(missing_quotes),
                ", ".join(missing_quotes[:10]),
            )
        quotes: list[StockQuote] = [
            quotes_map.get(code) or StockQuote(code, code, 0.0, 0.0, 0.0)
            for code in codes
        ]

        stock_pairs = [(quote.code, quote.name) for quote in quotes]
        # 用 return_exceptions 等待两个分支都收尾，避免资金流失败时提前关闭 HTTP
        # 客户端导致还在运行的新闻请求报 "client has been closed"。
        flows_result, news_result = await asyncio.gather(
            data_client.fetch_fund_flows(stock_pairs),
            data_client.fetch_news_batch(
                stock_pairs,
                current.date(),
                page_size=config.news_page_size,
                max_links=config.max_news_links,
            ),
            return_exceptions=True,
        )
        if isinstance(flows_result, BaseException):
            raise flows_result
        if isinstance(news_result, BaseException):
            raise news_result
        flows_map = flows_result
        news_map = news_result

        stocks: list[StockMetrics] = []
        missing_funds = 0
        for quote in quotes:
            if quote.code not in flows_map:
                missing_funds += 1
            news = news_map.get(quote.code) or NewsResult()
            stocks.append(
                StockMetrics(
                    code=quote.code,
                    name=quote.name,
                    price=quote.price,
                    change_pct=quote.change_pct,
                    turnover=quote.turnover,
                    net_inflow=flows_map.get(quote.code, 0.0),
                    news_mentions=news.mention_count,
                    news_articles=list(news.articles),
                )
            )
        if missing_funds:
            logger.warning("有 %d 只成分股未匹配到资金流，按 0 处理", missing_funds)

        top = select_top(stocks, config.weights, config.top_n)
        hot_stocks: list[HotStock] = []
        for rank, scored in enumerate(top, start=1):
            metrics = scored.metrics
            links = tuple(metrics.news_articles[: config.max_news_links])
            summary = build_summary(
                board_name=board.name,
                change_pct=metrics.change_pct,
                turnover=metrics.turnover,
                net_inflow=metrics.net_inflow,
                news_mentions=metrics.news_mentions,
            )
            hot_stocks.append(
                HotStock(
                    rank=rank,
                    code=metrics.code,
                    name=metrics.name,
                    price=round(metrics.price, 3),
                    change_pct=metrics.change_pct,
                    turnover=round(metrics.turnover, 2),
                    net_inflow=round(metrics.net_inflow, 2),
                    news_mentions=metrics.news_mentions,
                    score=round(scored.score, 2),
                    factor_scores=scored.factors,
                    summary=summary,
                    news_links=links,
                )
            )

        return DailyReport(
            report_date=current.date(),
            generated_at=current,
            board=board,
            constituent_count=len(stocks),
            weights=config.weights,
            items=tuple(hot_stocks),
        )
    finally:
        if owns_client:
            await data_client.aclose()


async def run_once(
    config: Config,
    *,
    dry_run: bool = False,
    now: datetime | None = None,
    client: MarketDataClient | None = None,
    push_client: httpx.AsyncClient | None = None,
) -> int:
    """执行一次完整日报流程。

    返回 0 表示成功（--dry-run 时只要求报告生成成功）；任一推送渠道失败返回 1。
    """
    if not dry_run:
        config.require_channels()

    report = await collect_report(config, now=now, client=client)
    saved_path = save_report(report, config.report_dir)
    logger.info("日报已生成并保存：%s", saved_path)

    if dry_run:
        print(render_markdown(report), end="")
        return 0

    results = await push_report(report, config, client=push_client)
    if not results:
        raise ConfigError("未配置任何推送渠道")
    for result in results:
        if result.ok:
            logger.info("推送成功：%s", result.channel)
        else:
            logger.error("推送失败：%s - %s", result.channel, result.detail)
    return 0 if all(result.ok for result in results) else 1
