"""推送渠道工厂与并发分发。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from ..config import Config
from ..errors import ConfigError
from ..models import DailyReport
from .base import Notifier
from .dingtalk import DingTalkNotifier
from .email import EmailNotifier
from .feishu import FeishuNotifier
from .telegram import TelegramNotifier
from .wecom import WeComNotifier

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PushResult:
    channel: str
    ok: bool
    detail: str


def build_notifiers(config: Config, client: httpx.AsyncClient) -> list[Notifier]:
    notifiers: list[Notifier] = []
    for channel in config.push_channels:
        if channel == "wecom":
            if not config.wecom_webhook:
                raise ConfigError("缺少 WECOM_WEBHOOK")
            notifiers.append(WeComNotifier(config.wecom_webhook, client))
        elif channel == "feishu":
            if not config.feishu_webhook:
                raise ConfigError("缺少 FEISHU_WEBHOOK")
            notifiers.append(
                FeishuNotifier(
                    config.feishu_webhook, client, secret=config.feishu_secret
                )
            )
        elif channel == "dingtalk":
            if not config.dingtalk_webhook:
                raise ConfigError("缺少 DINGTALK_WEBHOOK")
            notifiers.append(
                DingTalkNotifier(
                    config.dingtalk_webhook, client, secret=config.dingtalk_secret
                )
            )
        elif channel == "telegram":
            if not config.telegram_bot_token or not config.telegram_chat_id:
                raise ConfigError("缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID")
            notifiers.append(
                TelegramNotifier(
                    config.telegram_bot_token, config.telegram_chat_id, client
                )
            )
        elif channel == "email":
            if not config.smtp_host or not config.smtp_from or not config.smtp_to:
                raise ConfigError("缺少 SMTP_HOST / SMTP_FROM / SMTP_TO")
            notifiers.append(
                EmailNotifier(
                    host=config.smtp_host,
                    port=config.smtp_port,
                    sender=config.smtp_from,
                    recipients=config.smtp_to,
                    username=config.smtp_user,
                    password=config.smtp_password,
                    security=config.smtp_security,
                    timeout=config.request_timeout,
                )
            )
        else:  # pragma: no cover - Config.from_env 已校验
            raise ConfigError(f"未知推送渠道：{channel}")
    return notifiers


async def _push_all(notifiers: Sequence[Notifier], report: DailyReport) -> list[PushResult]:
    async def push_one(notifier: Notifier) -> PushResult:
        try:
            await notifier.send(report)
            return PushResult(notifier.name, True, "ok")
        except Exception as exc:  # noqa: BLE001 - 单渠道失败不能阻塞其他渠道
            logger.warning(
                "推送到 %s 失败：%s", notifier.name, exc, exc_info=True
            )
            return PushResult(notifier.name, False, f"{type(exc).__name__}: {exc}")

    return list(await asyncio.gather(*(push_one(notifier) for notifier in notifiers)))


async def push_report(
    report: DailyReport,
    config: Config,
    *,
    client: httpx.AsyncClient | None = None,
    notifiers: Sequence[Notifier] | None = None,
) -> list[PushResult]:
    """并发推送到所有已启用渠道，返回每个渠道的结果。

    某个渠道失败不会抛出异常，也不会影响其他渠道。
    """
    if notifiers is not None:
        return await _push_all(notifiers, report)

    config.require_channels()
    owns_client = client is None
    http_client = client or httpx.AsyncClient(
        timeout=httpx.Timeout(config.request_timeout), follow_redirects=True
    )
    try:
        built = build_notifiers(config, http_client)
        return await _push_all(built, report)
    finally:
        if owns_client:
            await http_client.aclose()
