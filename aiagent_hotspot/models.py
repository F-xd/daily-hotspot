"""领域模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


@dataclass(frozen=True)
class Weights:
    """热度综合分权重，四项之和必须为 1。"""

    turnover: float = 0.40
    change_pct: float = 0.30
    net_inflow: float = 0.20
    news_mentions: float = 0.10

    def as_dict(self) -> dict[str, float]:
        return {
            "turnover": self.turnover,
            "change_pct": self.change_pct,
            "net_inflow": self.net_inflow,
            "news_mentions": self.news_mentions,
        }


@dataclass(frozen=True)
class Board:
    code: str
    name: str


@dataclass(frozen=True)
class StockQuote:
    code: str
    name: str
    price: float
    change_pct: float
    turnover: float


@dataclass(frozen=True)
class NewsArticle:
    title: str
    url: str
    source: str
    published_at: datetime


@dataclass(frozen=True)
class NewsResult:
    mention_count: int = 0
    articles: tuple[NewsArticle, ...] = ()


@dataclass
class StockMetrics:
    code: str
    name: str
    price: float
    change_pct: float
    turnover: float
    net_inflow: float
    news_mentions: int = 0
    news_articles: list[NewsArticle] = field(default_factory=list)


@dataclass(frozen=True)
class FactorScores:
    turnover: float
    change_pct: float
    net_inflow: float
    news_mentions: float

    def as_dict(self) -> dict[str, float]:
        return {
            "turnover": self.turnover,
            "change_pct": self.change_pct,
            "net_inflow": self.net_inflow,
            "news_mentions": self.news_mentions,
        }


@dataclass(frozen=True)
class ScoredStock:
    metrics: StockMetrics
    factors: FactorScores
    score: float


@dataclass(frozen=True)
class HotStock:
    rank: int
    code: str
    name: str
    price: float
    change_pct: float
    turnover: float
    net_inflow: float
    news_mentions: int
    score: float
    factor_scores: FactorScores
    summary: str
    news_links: tuple[NewsArticle, ...]


@dataclass(frozen=True)
class DailyReport:
    report_date: date
    generated_at: datetime
    board: Board
    constituent_count: int
    weights: Weights
    items: tuple[HotStock, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_date": self.report_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "board": {"code": self.board.code, "name": self.board.name},
            "constituent_count": self.constituent_count,
            "weights": self.weights.as_dict(),
            "items": [
                {
                    "rank": item.rank,
                    "code": item.code,
                    "name": item.name,
                    "price": item.price,
                    "change_pct": item.change_pct,
                    "turnover": item.turnover,
                    "net_inflow": item.net_inflow,
                    "news_mentions": item.news_mentions,
                    "score": item.score,
                    "factor_scores": item.factor_scores.as_dict(),
                    "summary": item.summary,
                    "news_links": [
                        {
                            "title": article.title,
                            "url": article.url,
                            "source": article.source,
                            "published_at": article.published_at.isoformat(),
                        }
                        for article in item.news_links
                    ],
                }
                for item in self.items
            ],
        }
