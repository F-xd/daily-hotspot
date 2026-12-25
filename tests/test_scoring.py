from __future__ import annotations

import unittest

from aiagent_hotspot.models import FactorScores, StockMetrics, Weights
from aiagent_hotspot.scoring import normalize, score_stocks, select_top


def stock(code: str, turnover: float, change: float, inflow: float, news: int) -> StockMetrics:
    return StockMetrics(
        code=code,
        name=f"股票{code}",
        price=10.0,
        change_pct=change,
        turnover=turnover,
        net_inflow=inflow,
        news_mentions=news,
    )


class NormalizeTests(unittest.TestCase):
    def test_min_max(self) -> None:
        self.assertEqual(normalize([-5.0, 0.0, 5.0]), [0.0, 50.0, 100.0])

    def test_all_equal_returns_zero(self) -> None:
        self.assertEqual(normalize([3.0, 3.0, 3.0]), [0.0, 0.0, 0.0])
        self.assertEqual(normalize([0.0, 0.0]), [0.0, 0.0])

    def test_empty(self) -> None:
        self.assertEqual(normalize([]), [])


class ScoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.stocks = [
            stock("A", turnover=100.0, change=1.0, inflow=10.0, news=2),
            stock("B", turnover=50.0, change=5.0, inflow=5.0, news=0),
            stock("C", turnover=10.0, change=-2.0, inflow=-5.0, news=5),
            stock("D", turnover=0.0, change=0.0, inflow=0.0, news=1),
        ]

    def test_weighted_score_and_order(self) -> None:
        scored = score_stocks(self.stocks, Weights())
        self.assertEqual([item.metrics.code for item in scored], ["A", "B", "D", "C"])

        by_code = {item.metrics.code: item for item in scored}
        self.assertAlmostEqual(by_code["A"].score, 76.857142857, places=6)
        self.assertAlmostEqual(by_code["B"].score, 63.333333333, places=6)
        self.assertAlmostEqual(by_code["D"].score, 17.238095238, places=6)
        self.assertAlmostEqual(by_code["C"].score, 14.0, places=6)
        self.assertEqual(
            by_code["A"].factors,
            FactorScores(
                turnover=100.0, change_pct=42.86, net_inflow=100.0, news_mentions=40.0
            ),
        )

    def test_select_top(self) -> None:
        top = select_top(self.stocks, Weights(), 3)
        self.assertEqual([item.metrics.code for item in top], ["A", "B", "D"])

    def test_top_n_zero_or_negative(self) -> None:
        self.assertEqual(select_top(self.stocks, Weights(), 0), [])
        self.assertEqual(select_top(self.stocks, Weights(), -1), [])

    def test_empty(self) -> None:
        self.assertEqual(score_stocks([], Weights()), [])

    def test_zero_variance_and_stable_tie_break(self) -> None:
        stocks = [stock("000002", 10.0, 1.0, 2.0, 1), stock("000001", 10.0, 1.0, 2.0, 1)]
        scored = score_stocks(stocks, Weights())
        self.assertEqual([item.score for item in scored], [0.0, 0.0])
        self.assertEqual([item.metrics.code for item in scored], ["000001", "000002"])

    def test_tie_break_by_turnover_then_change(self) -> None:
        # 自定义权重仅看新闻，构造总分相同但成交额不同的两只股票。
        weights = Weights(turnover=0.0, change_pct=0.0, net_inflow=0.0, news_mentions=1.0)
        stocks = [
            stock("000001", 5.0, 1.0, 0.0, 3),
            stock("000002", 50.0, 1.0, 0.0, 3),
        ]
        scored = score_stocks(stocks, weights)
        self.assertEqual(scored[0].score, scored[1].score)
        self.assertEqual([item.metrics.code for item in scored], ["000002", "000001"])


if __name__ == "__main__":
    unittest.main()
