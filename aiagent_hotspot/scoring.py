"""热度综合分计算。"""

from __future__ import annotations

from collections.abc import Sequence

from .models import FactorScores, ScoredStock, StockMetrics, Weights

_EPSILON = 1e-12


def normalize(values: Sequence[float]) -> list[float]:
    """板块内 min-max 归一化到 0~100；所有值相同时记为 0 分。"""
    if not values:
        return []
    low, high = min(values), max(values)
    if high - low <= _EPSILON:
        return [0.0 for _ in values]
    span = high - low
    return [(value - low) / span * 100.0 for value in values]


def score_stocks(stocks: Sequence[StockMetrics], weights: Weights) -> list[ScoredStock]:
    """计算所有成分股的热度分，并按热度降序返回。

    归一化在当日板块成分股截面内完成，因此成交额、涨跌幅、资金净流入可以
    按 40% / 30% / 20% / 10% 直接加权。
    """
    if not stocks:
        return []

    turnover_scores = normalize([stock.turnover for stock in stocks])
    change_scores = normalize([stock.change_pct for stock in stocks])
    inflow_scores = normalize([stock.net_inflow for stock in stocks])
    news_scores = normalize([float(stock.news_mentions) for stock in stocks])

    scored: list[ScoredStock] = []
    for stock, s_turnover, s_change, s_inflow, s_news in zip(
        stocks, turnover_scores, change_scores, inflow_scores, news_scores
    ):
        total = (
            weights.turnover * s_turnover
            + weights.change_pct * s_change
            + weights.net_inflow * s_inflow
            + weights.news_mentions * s_news
        )
        factors = FactorScores(
            turnover=round(s_turnover, 2),
            change_pct=round(s_change, 2),
            net_inflow=round(s_inflow, 2),
            news_mentions=round(s_news, 2),
        )
        scored.append(ScoredStock(metrics=stock, factors=factors, score=total))

    # 同分依次按成交额、涨跌幅、代码排序，保证结果稳定可复现。
    scored.sort(
        key=lambda item: (
            -item.score,
            -item.metrics.turnover,
            -item.metrics.change_pct,
            item.metrics.code,
        )
    )
    return scored


def select_top(
    stocks: Sequence[StockMetrics], weights: Weights, top_n: int
) -> list[ScoredStock]:
    if top_n <= 0:
        return []
    return score_stocks(stocks, weights)[:top_n]
