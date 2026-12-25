"""环境变量配置。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Mapping

from dotenv import load_dotenv

from .errors import ConfigError
from .models import Weights

VALID_CHANNELS = ("wecom", "feishu", "dingtalk", "telegram", "email")
DEFAULT_BOARD_ALIASES = ("AI智能体", "AI Agent", "AIAgent", "智能体")
VALID_SMTP_SECURITY = ("ssl", "starttls", "none")
DEFAULT_SMTP_PORTS = {"ssl": 465, "starttls": 587, "none": 25}
VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class Config:
    # 板块与筛选
    board_code: str | None = "BK0809"
    board_name: str = "AI智能体"
    board_aliases: tuple[str, ...] = DEFAULT_BOARD_ALIASES
    top_n: int = 10
    weights: Weights = field(default_factory=Weights)

    # 数据抓取
    news_page_size: int = 100
    max_news_links: int = 2
    news_concurrency: int = 8
    request_timeout: float = 15.0
    http_retries: int = 2
    http_backoff: float = 0.5

    # 运行与存储
    run_at: time = time(11, 0)
    report_dir: Path = Path("data/reports")
    log_level: str = "INFO"

    # 推送渠道
    push_channels: tuple[str, ...] = ()
    wecom_webhook: str | None = None
    feishu_webhook: str | None = None
    feishu_secret: str | None = None
    dingtalk_webhook: str | None = None
    dingtalk_secret: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 465
    smtp_security: str = "ssl"
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_to: tuple[str, ...] = ()

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        load_env_file: bool = True,
    ) -> "Config":
        if env is None:
            if load_env_file:
                load_dotenv(override=False)
            env = os.environ

        def get(key: str, default: str | None = None) -> str | None:
            raw = env.get(key)
            if raw is None:
                return default
            value = raw.strip()
            return value if value != "" else default

        def get_int(key: str, default: int, *, minimum: int = 1) -> int:
            raw = get(key)
            if raw is None:
                return default
            try:
                value = int(raw)
            except ValueError as exc:
                raise ConfigError(f"{key} 必须是整数，当前为 {raw!r}") from exc
            if value < minimum:
                raise ConfigError(f"{key} 不能小于 {minimum}，当前为 {value}")
            return value

        def get_float(key: str, default: float, *, minimum: float | None = None) -> float:
            raw = get(key)
            if raw is None:
                return default
            try:
                value = float(raw)
            except ValueError as exc:
                raise ConfigError(f"{key} 必须是数字，当前为 {raw!r}") from exc
            if minimum is not None and value < minimum:
                raise ConfigError(f"{key} 不能小于 {minimum}，当前为 {value}")
            return value

        raw_board_code = env.get("CONCEPT_BOARD_CODE")
        if raw_board_code is None:
            board_code: str | None = "BK0809"
        else:
            # 显式留空表示禁用代码直查，改为按板块名称别名查找。
            board_code = raw_board_code.strip() or None
        board_name = get("CONCEPT_BOARD_NAME", "AI智能体") or "AI智能体"
        aliases_raw = get("CONCEPT_BOARD_ALIASES")
        if aliases_raw:
            aliases = tuple(part.strip() for part in aliases_raw.split(",") if part.strip())
        else:
            aliases = DEFAULT_BOARD_ALIASES
        if board_name not in aliases:
            aliases = (board_name, *aliases)

        weights = Weights(
            turnover=get_float("WEIGHT_TURNOVER", 0.40),
            change_pct=get_float("WEIGHT_CHANGE", 0.30),
            net_inflow=get_float("WEIGHT_NET_INFLOW", 0.20),
            news_mentions=get_float("WEIGHT_NEWS", 0.10),
        )
        if any(value < 0 for value in weights.as_dict().values()):
            raise ConfigError("热度权重不能为负数")
        total_weight = sum(weights.as_dict().values())
        if abs(total_weight - 1.0) > 1e-6:
            raise ConfigError(f"四项热度权重之和必须为 1.0，当前为 {total_weight:g}")

        run_at_raw = get("RUN_AT", "11:00") or "11:00"
        run_at = _parse_run_at(run_at_raw)

        log_level = (get("LOG_LEVEL", "INFO") or "INFO").upper()
        if log_level not in VALID_LOG_LEVELS:
            raise ConfigError(f"LOG_LEVEL 必须是 {', '.join(VALID_LOG_LEVELS)} 之一")

        smtp_security = (get("SMTP_SECURITY", "ssl") or "ssl").lower()
        if smtp_security not in VALID_SMTP_SECURITY:
            raise ConfigError(f"SMTP_SECURITY 必须是 {', '.join(VALID_SMTP_SECURITY)} 之一")
        smtp_port = get_int("SMTP_PORT", DEFAULT_SMTP_PORTS[smtp_security])
        if smtp_port > 65535:
            raise ConfigError("SMTP_PORT 不能大于 65535")

        smtp_user = get("SMTP_USER")
        smtp_from = get("SMTP_FROM") or smtp_user
        smtp_to = tuple(
            part.strip()
            for part in (get("SMTP_TO") or "").replace(";", ",").split(",")
            if part.strip()
        )

        channel_values = {
            "wecom_webhook": get("WECOM_WEBHOOK"),
            "feishu_webhook": get("FEISHU_WEBHOOK"),
            "feishu_secret": get("FEISHU_SECRET"),
            "dingtalk_webhook": get("DINGTALK_WEBHOOK"),
            "dingtalk_secret": get("DINGTALK_SECRET"),
            "telegram_bot_token": get("TELEGRAM_BOT_TOKEN"),
            "telegram_chat_id": get("TELEGRAM_CHAT_ID"),
            "smtp_host": get("SMTP_HOST"),
            "smtp_user": smtp_user,
            "smtp_password": get("SMTP_PASSWORD"),
            "smtp_from": smtp_from,
        }

        raw_channels = get("PUSH_CHANNELS")
        if raw_channels:
            requested = _parse_channels(raw_channels)
            for channel in requested:
                _validate_channel(channel, channel_values, smtp_to)
            push_channels = requested
        else:
            # 未显式指定时，自动启用所有已配置完整凭证的渠道。
            detected: list[str] = []
            if channel_values["wecom_webhook"]:
                detected.append("wecom")
            if channel_values["feishu_webhook"]:
                detected.append("feishu")
            if channel_values["dingtalk_webhook"]:
                detected.append("dingtalk")
            if channel_values["telegram_bot_token"] and channel_values["telegram_chat_id"]:
                detected.append("telegram")
            if channel_values["smtp_host"] and channel_values["smtp_from"] and smtp_to:
                detected.append("email")
            push_channels = tuple(detected)

        return cls(
            board_code=board_code,
            board_name=board_name,
            board_aliases=aliases,
            top_n=get_int("TOP_N", 10),
            weights=weights,
            news_page_size=get_int("NEWS_PAGE_SIZE", 100),
            max_news_links=get_int("MAX_NEWS_LINKS", 2),
            news_concurrency=get_int("NEWS_CONCURRENCY", 8),
            request_timeout=get_float("REQUEST_TIMEOUT", 15.0, minimum=0.1),
            http_retries=get_int("HTTP_RETRIES", 2, minimum=0),
            http_backoff=get_float("HTTP_BACKOFF", 0.5, minimum=0.0),
            run_at=run_at,
            report_dir=Path(get("REPORT_DIR", "data/reports") or "data/reports"),
            log_level=log_level,
            push_channels=push_channels,
            wecom_webhook=channel_values["wecom_webhook"],
            feishu_webhook=channel_values["feishu_webhook"],
            feishu_secret=channel_values["feishu_secret"],
            dingtalk_webhook=channel_values["dingtalk_webhook"],
            dingtalk_secret=channel_values["dingtalk_secret"],
            telegram_bot_token=channel_values["telegram_bot_token"],
            telegram_chat_id=channel_values["telegram_chat_id"],
            smtp_host=channel_values["smtp_host"],
            smtp_port=smtp_port,
            smtp_security=smtp_security,
            smtp_user=smtp_user,
            smtp_password=channel_values["smtp_password"],
            smtp_from=channel_values["smtp_from"],
            smtp_to=smtp_to,
        )

    def require_channels(self) -> None:
        if not self.push_channels:
            raise ConfigError(
                "未配置任何推送渠道：请在 .env 中设置 PUSH_CHANNELS 及对应渠道凭证，"
                "或使用 --dry-run 仅生成报告。"
            )


def _parse_run_at(raw: str) -> time:
    parts = raw.split(":")
    if len(parts) != 2:
        raise ConfigError(f"RUN_AT 必须是 HH:MM 格式（24 小时制），当前为 {raw!r}")
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ConfigError(f"RUN_AT 必须是 HH:MM 格式（24 小时制），当前为 {raw!r}") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ConfigError(f"RUN_AT 超出范围，当前为 {raw!r}")
    return time(hour, minute)


def _parse_channels(raw: str) -> tuple[str, ...]:
    channels: list[str] = []
    for part in raw.split(","):
        channel = part.strip().lower()
        if not channel:
            continue
        if channel not in VALID_CHANNELS:
            raise ConfigError(
                f"未知推送渠道 {channel!r}，可选值：{', '.join(VALID_CHANNELS)}"
            )
        if channel not in channels:
            channels.append(channel)
    if not channels:
        raise ConfigError("PUSH_CHANNELS 不能为空；留空可自动识别已配置渠道")
    return tuple(channels)


def _validate_channel(
    channel: str,
    values: Mapping[str, str | None],
    smtp_to: tuple[str, ...],
) -> None:
    if channel == "wecom":
        if not values["wecom_webhook"]:
            raise ConfigError("启用企业微信推送需要设置 WECOM_WEBHOOK")
    elif channel == "feishu":
        if not values["feishu_webhook"]:
            raise ConfigError("启用飞书推送需要设置 FEISHU_WEBHOOK")
    elif channel == "dingtalk":
        if not values["dingtalk_webhook"]:
            raise ConfigError("启用钉钉推送需要设置 DINGTALK_WEBHOOK")
    elif channel == "telegram":
        missing = [
            env_name
            for key, env_name in (
                ("telegram_bot_token", "TELEGRAM_BOT_TOKEN"),
                ("telegram_chat_id", "TELEGRAM_CHAT_ID"),
            )
            if not values[key]
        ]
        if missing:
            raise ConfigError(f"启用 Telegram 推送需要设置 {', '.join(missing)}")
    elif channel == "email":
        missing = []
        if not values["smtp_host"]:
            missing.append("SMTP_HOST")
        if not values["smtp_from"]:
            missing.append("SMTP_FROM（或 SMTP_USER）")
        if not smtp_to:
            missing.append("SMTP_TO")
        if missing:
            raise ConfigError(f"启用邮件推送需要设置 {', '.join(missing)}")
