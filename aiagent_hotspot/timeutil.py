"""北京时间工具。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

# 北京时间没有夏令时，固定 UTC+8，避免 Windows 缺少 tzdata 时 ZoneInfo 不可用。
BEIJING_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")


def now_beijing() -> datetime:
    return datetime.now(BEIJING_TZ)


def ensure_beijing(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=BEIJING_TZ)
    return value.astimezone(BEIJING_TZ)
