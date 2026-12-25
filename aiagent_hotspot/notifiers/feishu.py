"""飞书群自定义机器人（支持签名校验）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

import httpx

from ..errors import NotificationError
from ..models import DailyReport
from ..render import MARKDOWN_TITLE, render_markdown, split_text

FEISHU_MAX_BYTES = 25_000


def feishu_sign(timestamp: str, secret: str) -> str:
    """飞书自定义机器人签名：以 "{timestamp}\\n{secret}" 为 HMAC-SHA256 密钥。"""
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(
        string_to_sign.encode("utf-8"), digestmod=hashlib.sha256
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


class FeishuNotifier:
    name = "feishu"

    def __init__(
        self,
        webhook_url: str,
        client: httpx.AsyncClient,
        secret: str | None = None,
    ) -> None:
        self._webhook_url = webhook_url
        self._client = client
        self._secret = secret

    async def send(self, report: DailyReport) -> None:
        chunks = split_text(render_markdown(report), max_bytes=FEISHU_MAX_BYTES)
        for index, chunk in enumerate(chunks):
            title = f"{MARKDOWN_TITLE} · {report.report_date.isoformat()}"
            if len(chunks) > 1:
                title = f"{title}（{index + 1}/{len(chunks)}）"
            payload: dict[str, object] = {
                "msg_type": "interactive",
                "card": {
                    "config": {"wide_screen_mode": True},
                    "header": {
                        "template": "blue",
                        "title": {"tag": "plain_text", "content": title},
                    },
                    "elements": [{"tag": "markdown", "content": chunk}],
                },
            }
            if self._secret:
                timestamp = str(int(time.time()))
                payload["timestamp"] = timestamp
                payload["sign"] = feishu_sign(timestamp, self._secret)
            try:
                response = await self._client.post(self._webhook_url, json=payload)
            except httpx.HTTPError as exc:
                raise NotificationError(f"飞书网络请求失败：{exc}") from exc
            self._check(response)

    @staticmethod
    def _check(response: httpx.Response) -> None:
        try:
            data = response.json()
        except ValueError as exc:
            raise NotificationError(
                f"飞书返回非 JSON（HTTP {response.status_code}）"
            ) from exc
        code = data.get("code")
        if code is None:
            code = data.get("StatusCode")
        if response.status_code >= 400 or str(code) != "0":
            raise NotificationError(
                "飞书推送失败："
                f"HTTP {response.status_code}，code={code}，"
                f"msg={data.get('msg') or data.get('StatusMessage')}"
            )
