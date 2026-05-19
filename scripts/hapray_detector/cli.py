from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Optional

from .config import DEFAULT_RULES_PATH, DEFAULT_SETTINGS_PATH, default_output_path, load_rules, load_settings, resolve_report_root
from .extractor import extract_features
from .matcher import match_rules


def write_result(data: Dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def format_condition_value(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if value is None:
        return "null"
    return str(value)


def summarize_evidence(items: list[Dict[str, Any]]) -> list[Dict[str, Any]]:
    return [
        {
            "metric": item.get("metric"),
            "actual": item.get("actual"),
            "condition": f"{item.get('operator', '>=')} {format_condition_value(item.get('threshold'))}",
            "description": item.get("description", ""),
        }
        for item in items
        if item.get("passed")
    ]


def build_hit_problems(matches: list[Dict[str, Any]]) -> Dict[str, Any]:
    problems = []
    for index, match in enumerate(matches, start=1):
        target_step = match.get("target_step", {})
        problem = {
            "index": index,
            "rule_id": match.get("rule_id"),
            "problem_type": match.get("problem_type"),
            "rule_name": match.get("rule_name"),
            "severity": match.get("severity"),
            "category": match.get("category"),
            "scene": match.get("scene"),
            "target_step_id": target_step.get("step_id"),
            "target_step_name": target_step.get("step_name"),
            "key_evidence": summarize_evidence(match.get("condition_evidence", [])),
            "evidence": match.get("evidence", []),
            "condition_passed": f"{match.get('passed_conditions')}/{match.get('required_conditions')}",
            "supporting_condition_passed": (
                f"{match.get('passed_supporting_conditions')}/{match.get('required_supporting_conditions')}"
            ),
            "suggestion": match.get("suggestion", ""),
        }
        if "baseline_step" in match:
            baseline_step = match["baseline_step"]
            problem["baseline_step_id"] = baseline_step.get("step_id")
            problem["baseline_step_name"] = baseline_step.get("step_name")
        problems.append(problem)

    return {
        "has_hits": bool(matches),
        "count": len(matches),
        "items": problems,
    }


def build_diagnosis(matches: list[Dict[str, Any]]) -> Dict[str, Any]:
    if not matches:
        return {
            "status": "healthy",
            "summary": "未检出已知性能问题",
            "matched_rules": [],
            "problem_count": 0,
        }

    matched_rules = []
    seen = set()
    for match in matches:
        rule_id = match.get("rule_id")
        if rule_id in seen:
            continue
        seen.add(rule_id)
        matched_rules.append(
            {
                "rule_id": rule_id,
                "rule_name": match.get("rule_name"),
                "problem_type": match.get("problem_type"),
                "severity": match.get("severity"),
            }
        )

    return {
        "status": "problem_detected",
        "summary": f"检出 {len(matches)} 个已知性能问题命中",
        "matched_rules": matched_rules,
        "problem_count": len(matches),
    }


def run(report_arg: str, settings_path: Optional[Path], rules_path: Optional[Path], output_path: Optional[Path]) -> Path:
    settings = load_settings(settings_path)
    report_root = resolve_report_root(report_arg, settings)
    if not report_root.exists():
        raise FileNotFoundError(f"Report directory does not exist: {report_root}")

    rules = load_rules(rules_path)
    features = extract_features(report_root)
    matches = match_rules(features, rules)
    result = {
        "diagnosis": build_diagnosis(matches),
        "hit_problems": build_hit_problems(matches),
        "matches_count": len(matches),
        "matches": matches,
        "rules_count": len(rules),
        "features": features,
    }

    output = output_path or default_output_path(settings)
    write_result(result, output)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract Hapray report features and match performance rules.")
    parser.add_argument(
        "report_root",
        help=(
            "Path to a Hapray report directory, or a report id such as 20260423182456 "
            "when reports_root is configured in tools/settings.json."
        ),
    )
    parser.add_argument(
        "--settings",
        type=Path,
        default=None,
        help=f"Optional settings JSON file. Defaults to {DEFAULT_SETTINGS_PATH}.",
    )
    parser.add_argument(
        "--rules",
        type=Path,
        default=None,
        help=f"Optional JSON rule file. Defaults to {DEFAULT_RULES_PATH}.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output JSON path. Defaults to a timestamped file under the configured output_dir.",
    )
    args = parser.parse_args()

    output = run(args.report_root, args.settings, args.rules, args.output)
    print(f"Wrote result to: {output}")
    return 0
