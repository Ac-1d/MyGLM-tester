#!/usr/bin/env python3
"""Run rule-based performance issue analysis for a Hapray report directory."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

try:
    from scripts.hapray_detector.cli import run as run_detector
except ModuleNotFoundError:  # pragma: no cover - used when executed as a script file.
    from hapray_detector.cli import run as run_detector


def analyze_report(report_dir: Path, output_path: Path) -> dict[str, Any]:
    output = run_detector(
        str(report_dir),
        settings_path=None,
        rules_path=None,
        output_path=output_path,
    )
    return json.loads(output.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze a Hapray report for known performance issues.")
    parser.add_argument("--report-dir", required=True, type=Path, help="Hapray report directory to analyze")
    parser.add_argument("--output", required=True, type=Path, help="Output JSON path")
    args = parser.parse_args()

    try:
        analysis = analyze_report(args.report_dir, args.output)
    except Exception as exc:
        print(json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False))
        return 1

    print(
        json.dumps(
            {
                "success": True,
                "output_path": str(args.output),
                "analysis": analysis,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
