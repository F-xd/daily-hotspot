"""命令行入口。"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from datetime import datetime

from . import __version__
from .config import Config
from .errors import ConfigError, DataSourceError
from .pipeline import run_once
from .scheduler import run_scheduler
from .timeutil import BEIJING_TZ

logger = logging.getLogger("aiagent_hotspot")


def _beijing_time(seconds: float) -> object:
    return datetime.fromtimestamp(seconds, BEIJING_TZ).timetuple()


def _configure_logging(level_name: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level_name),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # 无论容器或服务器本地时区如何，日志时间统一显示北京时间。
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    formatter.converter = _beijing_time  # type: ignore[method-assign]
    for handler in logging.getLogger().handlers:
        handler.setFormatter(formatter)
    # 腾讯/新浪/东财按批次请求，关闭 httpx 的逐条 URL 日志，避免刷屏。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aiagent-hotspot",
        description="A 股 AI Agent 概念板块每日热度榜：抓取 → 打分 → 摘要 → 多渠道推送",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="立即执行一次日报")
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只生成并打印报告，不推送（无需配置渠道凭证）",
    )

    schedule_parser = subparsers.add_parser(
        "schedule",
        help="常驻运行，每天 11:00（北京时间）自动执行（可用 RUN_AT 调整）",
    )
    schedule_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="定时生成并打印报告，但不推送",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = Config.from_env()
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    _configure_logging(config.log_level)

    try:
        if not args.dry_run:
            config.require_channels()
        if args.command == "run":
            return asyncio.run(run_once(config, dry_run=args.dry_run))

        logger.info(
            "定时任务已启动：每天 %s（北京时间）执行；按 Ctrl+C 停止",
            config.run_at.strftime("%H:%M"),
        )
        asyncio.run(run_scheduler(config, dry_run=args.dry_run))
        return 0
    except ConfigError as exc:
        logger.error("%s", exc)
        return 2
    except DataSourceError as exc:
        logger.error("数据抓取失败：%s", exc)
        return 3
    except KeyboardInterrupt:
        logger.info("已停止")
        return 130
    except Exception:  # noqa: BLE001 - CLI 兜底，输出完整堆栈便于排查
        logger.exception("任务执行失败")
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
