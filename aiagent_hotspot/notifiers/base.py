"""推送器协议。"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..models import DailyReport


@runtime_checkable
class Notifier(Protocol):
    name: str

    async def send(self, report: DailyReport) -> None: ...
