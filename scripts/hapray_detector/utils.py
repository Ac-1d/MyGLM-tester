from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, Optional


def as_number(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def as_int(value: Any) -> Optional[int]:
    num = as_number(value)
    if num is None:
        return None
    return int(num)


def safe_read_json(path: Path) -> Optional[Any]:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def iter_files(root: Path, pattern: str) -> Iterable[Path]:
    try:
        yield from root.rglob(pattern)
    except OSError:
        return


def first_existing(paths: Iterable[Path]) -> Optional[Path]:
    for path in paths:
        if path.exists():
            return path
    return None


def get_by_path(obj: Dict[str, Any], dotted: str) -> Any:
    current: Any = obj
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def normalize_header(value: Any) -> str:
    return "" if value is None else str(value).strip()


def compare(left: Any, operator: str, right: Any) -> bool:
    if operator == "exists":
        return left is not None
    if operator == "not_exists":
        return left is None
    if operator == "contains":
        return left is not None and right is not None and str(right) in str(left)

    if operator in {"==", "!="}:
        left_num = as_number(left)
        right_num = as_number(right)
        if left_num is not None and right_num is not None:
            result = left_num == right_num
        else:
            result = left == right
        return result if operator == "==" else not result

    left_num = as_number(left)
    right_num = as_number(right)
    if left_num is None or right_num is None:
        return False

    if operator == ">":
        return left_num > right_num
    if operator == ">=":
        return left_num >= right_num
    if operator == "<":
        return left_num < right_num
    if operator == "<=":
        return left_num <= right_num
    raise ValueError(f"Unsupported operator: {operator}")

