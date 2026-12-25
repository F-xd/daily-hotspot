"""每天北京时间 11:00 自动运行的内置调度器。"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time as dt_time, timedelta

from .config import Config
from .pipeline import run_once
from .timeutil import ensure_beijing, now_beijing

logger = logging.getLogger(__name__)


def next_run_time(now: datetime, at: dt_time) -> datetime:
    """返回严格晚于 now 的下一个北京时间 at 时刻。"""
    current = ensure_beijing(now)
    candidate = current.replace(
        hour=at.hour, minute=at.minute, second=0, microsecond=0
    )
    if candidate <= current:
        candidate += timedelta(days=1)
    return candidate


async def run_scheduler(config: Config, *, dry_run: bool = False) -> None:
    """常驻循环：每天到点执行一次；单次失败只记录日志，不退出进程。"""
    next_run = next_run_time(now_beijing(), config.run_at)
    while True:
        current = now_beijing()
        delay = (next_run - current).total_seconds()
        if delay > 0:
            logger.info(
                "下次运行：%s（北京时间）",
                next_run.strftime("%Y-%m-%d %H:%M:%S"),
            )
            await asyncio.sleep(delay)
        try:
            exit_code = await run_once(config, dry_run=dry_run)
            if exit_code != 0:
                logger.error(
                    "本次日报已生成，但部分推送渠道失败（exit=%d），等待下次计划",
                    exit_code,
                )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 常驻调度不能因单次失败退出
            logger.exception("本次日报任务执行失败，等待下次计划")

        after_run = now_beijing()
        # 以本次计划时间 + 1 秒为基准，即使定时器提前唤醒也不会同一天重复执行。
        next_run = next_run_time(
            max(after_run, next_run + timedelta(seconds=1)), config.run_at
        )
