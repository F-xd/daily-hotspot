"""测试用样本数据。"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from aiagent_hotspot.models import (
    Board,
    DailyReport,
    FactorScores,
    HotStock,
    NewsArticle,
    Weights,
)
from aiagent_hotspot.timeutil import BEIJING_TZ


def make_article(
    title: str = "天融信12月25日龙虎榜数据",
    url: str = "https://finance.eastmoney.com/a/202612253964382427.html",
    source: str = "证券时报网",
    minute: int = 10,
) -> NewsArticle:
    return NewsArticle(
        title=title,
        url=url,
        source=source,
        published_at=datetime(2026, 12, 25, 16, minute, 0, tzinfo=BEIJING_TZ),
    )


def make_report() -> DailyReport:
    first = HotStock(
        rank=1,
        code="002212",
        name="天融信",
        price=8.47,
        change_pct=10.0,
        turnover=936_637_880.0,
        net_inflow=163_598_693.0,
        news_mentions=46,
        score=68.31,
        factor_scores=FactorScores(
            turnover=28.5,
            change_pct=100.0,
            net_inflow=84.5,
            news_mentions=100.0,
        ),
        summary="AI智能体热股：涨10.00%，成交9.37亿，主力净流入1.64亿，当日新闻46条。",
        news_links=(
            make_article(),
            make_article(
                title="天融信(002212)龙虎榜数据(12-25)",
                url="https://stock.eastmoney.com/a/202612253964352886.html",
                source="东方财富Choice数据",
                minute=9,
            ),
        ),
    )
    second = HotStock(
        rank=2,
        code="603383",
        name="顶点软件",
        price=29.94,
        change_pct=5.13,
        turnover=392_590_126.0,
        net_inflow=20_589_641.0,
        news_mentions=0,
        score=52.0,
        factor_scores=FactorScores(
            turnover=20.0,
            change_pct=80.0,
            net_inflow=30.0,
            news_mentions=0.0,
        ),
        summary="AI智能体热股：涨5.13%，成交3.93亿，主力净流入2058.96万，当日暂无新闻。",
        news_links=(),
    )
    return DailyReport(
        report_date=datetime(2026, 12, 25, 11, 0, tzinfo=BEIJING_TZ).date(),
        generated_at=datetime(2026, 12, 25, 11, 0, tzinfo=BEIJING_TZ),
        board=Board(code="BK0809", name="AI智能体"),
        constituent_count=202,
        weights=Weights(),
        items=(first, second),
    )


def with_items(report: DailyReport, items: tuple[HotStock, ...]) -> DailyReport:
    return replace(report, items=items)
