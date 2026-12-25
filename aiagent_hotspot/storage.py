"""日报 JSON 落盘，便于审计与二次分发。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .models import DailyReport


def save_report(report: DailyReport, report_dir: Path) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"{report.report_date.isoformat()}-{report.board.code or 'board'}.json"
    tmp_path = path.with_suffix(".json.tmp")
    payload = json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
    tmp_path.write_text(payload + "\n", encoding="utf-8")
    os.replace(tmp_path, path)
    return path
