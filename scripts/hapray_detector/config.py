from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .utils import safe_read_json


TOOLS_DIR = Path(__file__).resolve().parent
DEFAULT_RULES_PATH = TOOLS_DIR / "rules.json"
DEFAULT_SETTINGS_PATH = TOOLS_DIR / "settings.json"
DEFAULT_RESULTS_DIR = TOOLS_DIR / "results"


def load_settings(path: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        path = DEFAULT_SETTINGS_PATH
    if not path.exists():
        return {}
    data = safe_read_json(path)
    if isinstance(data, dict):
        return data
    raise ValueError(f"Invalid settings file: {path}")


def load_rules(path: Optional[Path]) -> List[Dict[str, Any]]:
    if path is None:
        path = DEFAULT_RULES_PATH
    if not path.exists():
        raise FileNotFoundError(f"Rules file does not exist: {path}")
    data = safe_read_json(path)
    if isinstance(data, dict) and isinstance(data.get("rules"), list):
        return data["rules"]
    if isinstance(data, list):
        return data
    raise ValueError(f"Invalid rules file: {path}")


def resolve_report_root(report_arg: str, settings: Dict[str, Any]) -> Path:
    report_path = Path(report_arg)
    if report_path.exists():
        return report_path

    reports_root = settings.get("reports_root")
    if reports_root:
        candidate = Path(str(reports_root)) / report_arg
        if candidate.exists():
            return candidate

    return report_path


def default_output_path(settings: Dict[str, Any]) -> Path:
    output_dir = Path(str(settings.get("output_dir") or DEFAULT_RESULTS_DIR))
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    return output_dir / f"hapray_detection_result_{timestamp}.json"
