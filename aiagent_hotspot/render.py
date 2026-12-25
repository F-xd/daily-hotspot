"""把日报渲染为各推送渠道需要的 Markdown / HTML / 纯文本。"""

from __future__ import annotations

import html

from .models import DailyReport, HotStock, NewsArticle, Weights
from .summarize import format_cny
from .timeutil import ensure_beijing

MARKDOWN_TITLE = "AI Agent 热度榜"


def format_pct(value: float) -> str:
    if abs(value) < 0.005:
        return "0.00%"
    return f"{value:+.2f}%"


def format_flow(net_inflow: float) -> str:
    if abs(net_inflow) < 1.0:
        return "主力持平"
    direction = "净流入" if net_inflow > 0 else "净流出"
    return f"主力{direction} {format_cny(net_inflow)}"


def _weight_line(weights: Weights) -> str:
    return (
        f"权重：成交额 {weights.turnover * 100:g}% · "
        f"涨跌幅 {weights.change_pct * 100:g}% · "
        f"资金净流入 {weights.net_inflow * 100:g}% · "
        f"新闻提及 {weights.news_mentions * 100:g}%"
    )


def _safe_url(url: str) -> str:
    candidate = str(url or "").strip()
    if candidate.startswith(("http://", "https://")):
        return candidate
    return ""


# ----------------------------------------------------------------- Markdown
def _md_escape(text: str) -> str:
    value = str(text or "").replace("\r", " ").replace("\n", " ").strip()
    for char in ("\\", "[", "]", "*", "`"):
        value = value.replace(char, f"\\{char}")
    return value


def _md_url(url: str) -> str:
    return _safe_url(url).replace("(", "%28").replace(")", "%29")


def _md_header(report: DailyReport) -> list[str]:
    generated = ensure_beijing(report.generated_at)
    return [
        f"**{MARKDOWN_TITLE} · {report.report_date.isoformat()}**",
        (
            f"板块：{_md_escape(report.board.name)}（{report.board.code}）"
            f"｜成分股 {report.constituent_count} 只"
            f"｜生成时间 {generated:%H:%M}（北京时间）"
        ),
        _weight_line(report.weights),
    ]


_MD_FOOTER = [
    "数据来源：东方财富（板块/新闻）· 腾讯行情 · 新浪资金流",
    "热度分为板块内相对评分，不构成投资建议。",
]


def _md_stock_block(item: HotStock) -> list[str]:
    factors = item.factor_scores
    lines = [
        f"**{item.rank}. {_md_escape(item.name)}（{item.code}）｜热度 {item.score:.2f}**",
        (
            f"涨跌幅 {format_pct(item.change_pct)}｜成交额 {format_cny(item.turnover)}"
            f"｜{format_flow(item.net_inflow)}｜当日新闻 {item.news_mentions} 条"
        ),
        (
            f"分项：成交额 {factors.turnover:.1f}｜涨跌 {factors.change_pct:.1f}"
            f"｜资金 {factors.net_inflow:.1f}｜新闻 {factors.news_mentions:.1f}"
        ),
        f"摘要：{_md_escape(item.summary)}",
    ]
    valid_links = [article for article in item.news_links if _md_url(article.url)]
    if valid_links:
        lines.append("关键新闻：")
        for article in valid_links:
            source = (
                f"（{_md_escape(article.source)}）" if article.source else ""
            )
            lines.append(
                f"- [{_md_escape(article.title)}]({_md_url(article.url)}){source}"
            )
    else:
        lines.append("关键新闻：当日暂无相关新闻")
    return lines


def render_markdown(report: DailyReport) -> str:
    lines = _md_header(report)
    lines.append("")
    for item in report.items:
        lines.extend(_md_stock_block(item))
        lines.append("")
    lines.extend(_MD_FOOTER)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- HTML
def _html_text(value: object) -> str:
    return html.escape(str(value), quote=True)


def _html_link(article: NewsArticle) -> str:
    url = _safe_url(article.url)
    if not url:
        return ""
    source = (
        f"（{_html_text(article.source)}）" if article.source else ""
    )
    return (
        f'<a href="{_html_text(url)}" style="color:#1d4ed8;text-decoration:none;">'
        f"{_html_text(article.title)}</a>{source}"
    )


def render_telegram_html(report: DailyReport) -> str:
    generated = ensure_beijing(report.generated_at)
    lines = [
        f"<b>{MARKDOWN_TITLE} · {report.report_date.isoformat()}</b>",
        (
            f"板块：{_html_text(report.board.name)}（{report.board.code}）"
            f"｜成分股 {report.constituent_count} 只"
            f"｜生成时间 {generated:%H:%M}（北京时间）"
        ),
        _weight_line(report.weights),
        "",
    ]
    for item in report.items:
        factors = item.factor_scores
        lines.append(
            f"<b>{item.rank}. {_html_text(item.name)}（{item.code}）"
            f"｜热度 {item.score:.2f}</b>"
        )
        lines.append(
            f"涨跌幅 {format_pct(item.change_pct)}｜成交额 {format_cny(item.turnover)}"
            f"｜{format_flow(item.net_inflow)}｜当日新闻 {item.news_mentions} 条"
        )
        lines.append(
            f"分项：成交额 {factors.turnover:.1f}｜涨跌 {factors.change_pct:.1f}"
            f"｜资金 {factors.net_inflow:.1f}｜新闻 {factors.news_mentions:.1f}"
        )
        lines.append(f"摘要：{_html_text(item.summary)}")
        rendered_links = [link for link in (_html_link(a) for a in item.news_links) if link]
        if rendered_links:
            lines.append("关键新闻：")
            lines.extend(f"- {link}" for link in rendered_links)
        else:
            lines.append("关键新闻：当日暂无相关新闻")
        lines.append("")
    lines.extend(
        [
            "数据来源：东方财富（板块/新闻）· 腾讯行情 · 新浪资金流",
            "热度分为板块内相对评分，不构成投资建议。",
        ]
    )
    return "\n".join(lines)


def render_plain_text(report: DailyReport) -> str:
    generated = ensure_beijing(report.generated_at)
    lines = [
        f"{MARKDOWN_TITLE} · {report.report_date.isoformat()}",
        (
            f"板块：{report.board.name}（{report.board.code}）"
            f"｜成分股 {report.constituent_count} 只"
            f"｜生成时间 {generated:%H:%M}（北京时间）"
        ),
        _weight_line(report.weights),
        "",
    ]
    for item in report.items:
        lines.append(
            f"{item.rank}. {item.name}（{item.code}）｜热度 {item.score:.2f}"
        )
        lines.append(
            f"涨跌幅 {format_pct(item.change_pct)}｜成交额 {format_cny(item.turnover)}"
            f"｜{format_flow(item.net_inflow)}｜当日新闻 {item.news_mentions} 条"
        )
        lines.append(f"摘要：{item.summary}")
        links = [article for article in item.news_links if _safe_url(article.url)]
        if links:
            lines.append("关键新闻：")
            for article in links:
                source = f"（{article.source}）" if article.source else ""
                lines.append(f"- {article.title}{source} {article.url}")
        else:
            lines.append("关键新闻：当日暂无相关新闻")
        lines.append("")
    lines.extend(
        [
            "数据来源：东方财富（板块/新闻）· 腾讯行情 · 新浪资金流",
            "热度分为板块内相对评分，不构成投资建议。",
        ]
    )
    return "\n".join(lines) + "\n"


def email_subject(report: DailyReport) -> str:
    return (
        f"{MARKDOWN_TITLE} · {report.report_date.isoformat()}"
        f"｜Top {len(report.items)}"
    )


def render_email_html(report: DailyReport) -> str:
    generated = ensure_beijing(report.generated_at)
    cards: list[str] = []
    for item in report.items:
        factors = item.factor_scores
        rendered_links = [link for link in (_html_link(a) for a in item.news_links) if link]
        if rendered_links:
            news_html = "".join(
                f'<div style="margin-top:4px;">• {link}</div>'
                for link in rendered_links
            )
            news_section = (
                '<div style="margin-top:10px;font-size:13px;line-height:1.7;color:#374151;">'
                f'<span style="color:#6b7280;">关键新闻：</span>{news_html}</div>'
            )
        else:
            news_section = (
                '<div style="margin-top:10px;font-size:13px;color:#6b7280;">'
                "关键新闻：当日暂无相关新闻</div>"
            )
        cards.append(
            f"""
            <div style="border:1px solid #e5e7eb;border-radius:10px;padding:16px 18px;margin:0 0 14px 0;background:#ffffff;">
              <div style="font-size:16px;font-weight:700;color:#111827;">
                <span style="display:inline-block;min-width:26px;color:#1d4ed8;">{item.rank}.</span>
                {_html_text(item.name)}
                <span style="font-weight:500;color:#6b7280;">（{item.code}）</span>
                <span style="float:right;font-size:13px;font-weight:600;color:#b45309;background:#fef3c7;border-radius:999px;padding:2px 10px;">
                  热度 {item.score:.2f}
                </span>
              </div>
              <div style="margin-top:10px;font-size:13px;line-height:1.7;color:#374151;">
                涨跌幅 <b>{format_pct(item.change_pct)}</b>
                ｜成交额 <b>{format_cny(item.turnover)}</b>
                ｜<b>{format_flow(item.net_inflow)}</b>
                ｜当日新闻 <b>{item.news_mentions}</b> 条
              </div>
              <div style="margin-top:4px;font-size:12px;color:#9ca3af;">
                分项：成交额 {factors.turnover:.1f}｜涨跌 {factors.change_pct:.1f}｜资金 {factors.net_inflow:.1f}｜新闻 {factors.news_mentions:.1f}
              </div>
              <div style="margin-top:10px;font-size:14px;line-height:1.7;color:#1f2937;">
                <span style="color:#6b7280;">摘要：</span>{_html_text(item.summary)}
              </div>
              {news_section}
            </div>
            """
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_html_text(email_subject(report))}</title>
</head>
<body style="margin:0;padding:24px 12px;background:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;">
  <div style="max-width:720px;margin:0 auto;">
    <div style="background:#1e3a8a;color:#ffffff;border-radius:12px 12px 0 0;padding:24px 26px;">
      <div style="font-size:22px;font-weight:700;letter-spacing:0.3px;">{MARKDOWN_TITLE}</div>
      <div style="margin-top:8px;font-size:14px;opacity:0.95;">
        {report.report_date.isoformat()} · {_html_text(report.board.name)}（{report.board.code}） · 成分股 {report.constituent_count} 只
      </div>
      <div style="margin-top:6px;font-size:12px;opacity:0.8;">
        {generated:%Y-%m-%d %H:%M}（北京时间） · {_html_text(_weight_line(report.weights))}
      </div>
    </div>
    <div style="background:#f9fafb;border:1px solid #e5e7eb;border-top:none;border-radius:0 0 12px 12px;padding:18px;">
      {''.join(cards)}
      <div style="font-size:12px;line-height:1.8;color:#6b7280;padding:4px 2px 0;">
        数据来源：东方财富（板块/新闻）· 腾讯行情 · 新浪资金流<br>
        热度分为板块内相对评分，不构成投资建议。
      </div>
    </div>
  </div>
</body>
</html>
"""


# ----------------------------------------------------------- 长消息分片工具
def split_text(
    text: str,
    *,
    max_chars: int | None = None,
    max_bytes: int | None = None,
) -> list[str]:
    """按段落/行/字符逐级切分文本，保证每片同时满足字符数与 UTF-8 字节上限。"""
    if max_chars is None and max_bytes is None:
        raise ValueError("max_chars 和 max_bytes 至少指定一个")
    if max_chars is not None and max_chars <= 0:
        raise ValueError("max_chars 必须为正整数")
    if max_bytes is not None and max_bytes <= 0:
        raise ValueError("max_bytes 必须为正整数")

    def fits(value: str) -> bool:
        if max_chars is not None and len(value) > max_chars:
            return False
        if max_bytes is not None and len(value.encode("utf-8")) > max_bytes:
            return False
        return True

    if fits(text):
        return [text]

    def hard_split(unit: str) -> list[str]:
        pieces: list[str] = []
        buffer = ""
        for char in unit:
            candidate = buffer + char
            if fits(candidate):
                buffer = candidate
                continue
            if buffer:
                pieces.append(buffer)
            buffer = char
            if not fits(buffer):
                raise ValueError("分片上限过小，无法容纳单个字符")
        if buffer:
            pieces.append(buffer)
        return pieces

    def pack_units(units: list[str], separator: str) -> list[str]:
        chunks: list[str] = []
        current = ""
        for unit in units:
            if not fits(unit):
                if current:
                    chunks.append(current)
                    current = ""
                pieces = hard_split(unit)
                chunks.extend(pieces[:-1])
                current = pieces[-1] if pieces else ""
                continue
            candidate = unit if not current else f"{current}{separator}{unit}"
            if fits(candidate):
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = unit
        if current:
            chunks.append(current)
        return chunks

    chunks: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        if not block:
            continue
        candidate = block if not current else f"{current}\n\n{block}"
        if fits(candidate):
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        if fits(block):
            current = block
            continue
        line_chunks = pack_units(block.split("\n"), "\n")
        chunks.extend(line_chunks[:-1])
        current = line_chunks[-1] if line_chunks else ""

    if current:
        chunks.append(current)
    result = [chunk.strip() for chunk in chunks if chunk.strip()]
    return result or [text.strip()]
