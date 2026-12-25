"""个股摘要生成（严格少于 50 个字符）。"""

from __future__ import annotations

MAX_SUMMARY_CHARS = 50  # 不含上限本身：最终长度必须 < 50


def format_cny(value: float) -> str:
    """把金额格式化为紧凑的中文单位，不带正负号。"""
    amount = abs(float(value))
    if amount >= 1e8:
        return f"{amount / 1e8:.2f}亿"
    if amount >= 1e4:
        return f"{amount / 1e4:.2f}万"
    return f"{amount:.0f}元"


def format_change_phrase(change_pct: float) -> str:
    if abs(change_pct) < 0.005:
        return "平盘"
    direction = "涨" if change_pct > 0 else "跌"
    return f"{direction}{abs(change_pct):.2f}%"


def format_flow_phrase(net_inflow: float) -> str:
    if abs(net_inflow) < 1.0:
        return "主力持平"
    direction = "净流入" if net_inflow > 0 else "净流出"
    return f"主力{direction}{format_cny(net_inflow)}"


def build_summary(
    *,
    board_name: str,
    change_pct: float,
    turnover: float,
    net_inflow: float,
    news_mentions: int,
    max_chars: int = MAX_SUMMARY_CHARS,
) -> str:
    """基于行情、资金与新闻计数生成确定性摘要，保证 len(summary) < max_chars。"""
    board_label = board_name.replace(" ", "").strip()
    prefix = f"{board_label}热股：" if 0 < len(board_label) <= 8 else "概念热股："
    change = format_change_phrase(change_pct)
    amount = format_cny(turnover)
    flow = format_flow_phrase(net_inflow)
    news = (
        f"当日新闻{news_mentions}条" if news_mentions > 0 else "当日暂无新闻"
    )

    candidates = (
        f"{prefix}{change}，成交{amount}，{flow}，{news}。",
        f"{change}，成交{amount}，{flow}，新闻{news_mentions}条。",
        f"{change}，成交{amount}，{flow}。",
        f"{change}，成交{amount}。",
    )
    for candidate in candidates:
        if len(candidate) < max_chars:
            return candidate
    # 极端长度兜底（正常数据不会走到这里）。
    return f"{change}，成交{amount}…"[: max_chars - 1]
