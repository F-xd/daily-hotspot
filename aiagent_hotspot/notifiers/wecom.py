"""企业微信群机器人。"""

from __future__ import annotations

import httpx

from ..errors import NotificationError
from ..models import DailyReport
from ..render import render_markdown, split_text


class WeComNotifier:
    name = "wecom"

    def __init__(self, webhook_url: str, client: httpx.AsyncClient) -> None:
        self._webhook_url = webhook_url
        self._client = client

    async def send(self, report: DailyReport) -> None:
        chunks = split_text(render_markdown(report), max_bytes=4000)
        for chunk in chunks:
            payload = {"msgtype": "markdown", "markdown": {"content": chunk}}
            try:
                response = await self._client.post(self._webhook_url, json=payload)
            except httpx.HTTPError as exc:
                raise NotificationError(f"企业微信网络请求失败：{exc}") from exc
            self._check(response)

    @staticmethod
    def _check(response: httpx.Response) -> None:
        try:
            data = response.json()
        except ValueError as exc:
            raise NotificationError(
                f"企业微信返回非 JSON（HTTP {response.status_code}）"
            ) from exc
        if response.status_code >= 400 or str(data.get("errcode")) != "0":
            raise NotificationError(
                "企业微信推送失败："
                f"HTTP {response.status_code}，errcode={data.get('errcode')}，"
                f"errmsg={data.get('errmsg')}"
            )
