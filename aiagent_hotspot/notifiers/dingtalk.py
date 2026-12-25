"""钉钉群自定义机器人（支持加签）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from ..errors import NotificationError
from ..models import DailyReport
from ..render import MARKDOWN_TITLE, render_markdown, split_text

DINGTALK_MAX_BYTES = 18_000


def dingtalk_sign(timestamp_ms: str, secret: str) -> str:
    string_to_sign = f"{timestamp_ms}\n{secret}"
    digest = hmac.new(
        secret.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha256
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def _merge_query(url: str, extra: dict[str, str]) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(extra)
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


class DingTalkNotifier:
    name = "dingtalk"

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
        chunks = split_text(render_markdown(report), max_bytes=DINGTALK_MAX_BYTES)
        for chunk in chunks:
            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "title": f"{MARKDOWN_TITLE} · {report.report_date.isoformat()}",
                    "text": chunk,
                },
            }
            url = self._webhook_url
            if self._secret:
                timestamp = str(int(time.time() * 1000))
                # httpx 传入 params 会覆盖 URL 原有查询串，这里手动合并 access_token。
                url = _merge_query(
                    self._webhook_url,
                    {
                        "timestamp": timestamp,
                        "sign": dingtalk_sign(timestamp, self._secret),
                    },
                )
            try:
                response = await self._client.post(url, json=payload)
            except httpx.HTTPError as exc:
                raise NotificationError(f"钉钉网络请求失败：{exc}") from exc
            self._check(response)

    @staticmethod
    def _check(response: httpx.Response) -> None:
        try:
            data = response.json()
        except ValueError as exc:
            raise NotificationError(
                f"钉钉返回非 JSON（HTTP {response.status_code}）"
            ) from exc
        if response.status_code >= 400 or str(data.get("errcode")) != "0":
            raise NotificationError(
                "钉钉推送失败："
                f"HTTP {response.status_code}，errcode={data.get('errcode')}，"
                f"errmsg={data.get('errmsg')}"
            )
