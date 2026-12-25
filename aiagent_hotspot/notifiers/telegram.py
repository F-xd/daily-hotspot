"""Telegram Bot 推送。"""

from __future__ import annotations

import httpx

from ..errors import NotificationError
from ..models import DailyReport
from ..render import render_telegram_html, split_text

TELEGRAM_MAX_CHARS = 3800  # 官方上限 4096，留出安全余量


class TelegramNotifier:
    name = "telegram"

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        client: httpx.AsyncClient,
    ) -> None:
        self._url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self._chat_id = chat_id
        self._client = client

    async def send(self, report: DailyReport) -> None:
        chunks = split_text(
            render_telegram_html(report), max_chars=TELEGRAM_MAX_CHARS
        )
        for chunk in chunks:
            payload = {
                "chat_id": self._chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
            try:
                response = await self._client.post(self._url, json=payload)
            except httpx.HTTPError as exc:
                raise NotificationError(f"Telegram 网络请求失败：{exc}") from exc
            self._check(response)

    @staticmethod
    def _check(response: httpx.Response) -> None:
        try:
            data = response.json()
        except ValueError as exc:
            raise NotificationError(
                f"Telegram 返回非 JSON（HTTP {response.status_code}）"
            ) from exc
        if response.status_code >= 400 or data.get("ok") is not True:
            raise NotificationError(
                "Telegram 推送失败："
                f"HTTP {response.status_code}，{data.get('description') or data}"
            )
