from __future__ import annotations

import re
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .utils import as_int, first_existing, iter_files, normalize_header, safe_read_json

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover - handled at runtime for users.
    load_workbook = None


def ensure_openpyxl() -> None:
    if load_workbook is None:
        raise RuntimeError(
            "openpyxl is required for reading Hapray xlsx summaries. "
            "Install it with: pip install openpyxl"
        )


def new_step(step_id: int, step_name: str = "") -> Dict[str, Any]:
    return {
        "step_id": step_id,
        "step_name": step_name,
        "hiperf": {},
        "ui": {},
        "memory": {},
        "trace": {},
        "logs": {},
    }


def read_summary_pivot(root: Path) -> Dict[str, Dict[str, Any]]:
    ensure_openpyxl()
    path = root / "summary_pivot.xlsx"
    scenarios: Dict[str, Dict[str, Any]] = {}
    if not path.exists():
        return scenarios

    wb = load_workbook(path, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return scenarios

    headers = [normalize_header(cell) for cell in rows[0]]
    index = {name: idx for idx, name in enumerate(headers)}
    if not {"scene", "step_id", "step_name"}.issubset(index):
        return scenarios

    for row in rows[1:]:
        scene_name = normalize_header(row[index["scene"]])
        step_id = as_int(row[index["step_id"]])
        step_name = normalize_header(row[index["step_name"]])
        if not scene_name or step_id is None:
            continue

        scene = scenarios.setdefault(scene_name, {"scene": scene_name, "steps": {}})
        step = scene["steps"].setdefault(str(step_id), new_step(step_id, step_name))
        step["step_name"] = step_name or step.get("step_name", "")
        if "count" in index:
            step["hiperf"]["count"] = as_int(row[index["count"]])
        if "app_count" in index:
            step["hiperf"]["app_count"] = as_int(row[index["app_count"]])
    return scenarios


def find_scenario_dirs(root: Path) -> List[Path]:
    scenario_dirs: List[Path] = []
    for child in root.iterdir():
        if child.is_dir() and (child / "steps.json").exists():
            scenario_dirs.append(child)
    for child in root.iterdir():
        if child.is_dir() and (child / "report").exists() and (child / "hiperf").exists():
            scenario_dirs.append(child)
    return sorted(set(scenario_dirs), key=lambda p: p.name)


def merge_steps_json(scenario: Dict[str, Any], scenario_dir: Path) -> None:
    data = safe_read_json(scenario_dir / "steps.json")
    if not isinstance(data, list):
        return
    for item in data:
        if not isinstance(item, dict):
            continue
        step_id = as_int(item.get("stepIdx")) or as_int(item.get("step_id"))
        if step_id is None:
            continue
        step = scenario["steps"].setdefault(str(step_id), new_step(step_id))
        description = normalize_header(item.get("description"))
        if description:
            step["step_name"] = description


def count_inspector_nodes(node: Any, depth: int = 1) -> Tuple[int, int]:
    if not isinstance(node, dict):
        return 0, depth - 1
    count = 1
    max_depth = depth
    children = node.get("children") or []
    if isinstance(children, list):
        for child in children:
            child_count, child_depth = count_inspector_nodes(child, depth + 1)
            count += child_count
            max_depth = max(max_depth, child_depth)
    return count, max_depth


def merge_ui_features(scenario: Dict[str, Any], scenario_dir: Path) -> None:
    ui_root = scenario_dir / "ui"
    if not ui_root.exists():
        return

    for step_dir in ui_root.glob("step*"):
        match = re.search(r"step(\d+)", step_dir.name)
        if not match:
            continue
        step_id = int(match.group(1))
        step = scenario["steps"].setdefault(str(step_id), new_step(step_id))
        pages_json = safe_read_json(step_dir / "pages.json")
        if isinstance(pages_json, list):
            step["ui"]["page_count"] = len(pages_json)
            step["ui"]["has_screenshot"] = any("screenshot" in p for p in pages_json if isinstance(p, dict))
            step["ui"]["has_inspector"] = any("inspector" in p for p in pages_json if isinstance(p, dict))

        component_counts: List[int] = []
        depths: List[int] = []
        for inspector_path in step_dir.glob("inspector_page_*.json"):
            inspector = safe_read_json(inspector_path)
            if inspector is None:
                continue
            count, depth = count_inspector_nodes(inspector)
            component_counts.append(count)
            depths.append(depth)

        if component_counts:
            step["ui"]["component_count_max"] = max(component_counts)
            step["ui"]["component_count_avg"] = round(statistics.mean(component_counts), 2)
        if depths:
            step["ui"]["tree_depth_max"] = max(depths)
            step["ui"]["tree_depth_avg"] = round(statistics.mean(depths), 2)


def parse_showmap_summary(path: Path) -> Optional[Dict[str, int]]:
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if "Summary" not in line:
            continue
        parts = line.split()
        nums = [as_int(part) for part in parts[:10]]
        if any(num is None for num in nums[:9]):
            continue
        return {
            "size_kb": nums[0],
            "rss_kb": nums[1],
            "pss_kb": nums[2],
            "shared_clean_kb": nums[3],
            "shared_dirty_kb": nums[4],
            "private_clean_kb": nums[5],
            "private_dirty_kb": nums[6],
            "swap_kb": nums[7],
            "swap_pss_kb": nums[8],
            "mapping_count": nums[9] or 0,
        }
    return None


def merge_memory_features(scenario: Dict[str, Any], scenario_dir: Path) -> None:
    mem_root = scenario_dir / "meminfo"
    if not mem_root.exists():
        return

    for step_dir in mem_root.glob("step*"):
        match = re.search(r"step(\d+)", step_dir.name)
        if not match:
            continue
        step_id = int(match.group(1))
        step = scenario["steps"].setdefault(str(step_id), new_step(step_id))

        summaries = []
        for showmap_path in step_dir.glob("dynamic_showmap/*.txt"):
            summary = parse_showmap_summary(showmap_path)
            if summary:
                summaries.append(summary)

        if summaries:
            for key in summaries[0]:
                values = [item[key] for item in summaries if item.get(key) is not None]
                if values:
                    step["memory"][f"{key}_max"] = max(values)
                    step["memory"][f"{key}_avg"] = round(statistics.mean(values), 2)
            step["memory"]["showmap_samples"] = len(summaries)

        step["memory"]["gpu_mem_files"] = len(list(step_dir.glob("dynamic_gpuMem/*.txt")))
        step["memory"]["dmabuff_files"] = len(list(step_dir.glob("dynamic_process_dmabuff_info/*.txt")))


def merge_trace_log_features(scenario: Dict[str, Any], scenario_dir: Path) -> None:
    for trace_path in scenario_dir.glob("htrace/step*/trace.htrace"):
        match = re.search(r"step(\d+)", str(trace_path))
        if not match:
            continue
        step_id = int(match.group(1))
        step = scenario["steps"].setdefault(str(step_id), new_step(step_id))
        step["trace"]["has_htrace"] = True
        step["trace"]["htrace_size_bytes"] = trace_path.stat().st_size

    log_root = scenario_dir / "log"
    if log_root.exists():
        scenario["log_file_count"] = sum(1 for file in iter_files(log_root, "*") if file.is_file())


def merge_report_workbook_features(scenario: Dict[str, Any], scenario_dir: Path) -> None:
    ensure_openpyxl()
    report_dir = scenario_dir / "report"
    if not report_dir.exists():
        return
    xlsx_path = first_existing(report_dir.glob("*.xlsx"))
    if xlsx_path is None:
        return

    wb = load_workbook(xlsx_path, data_only=True, read_only=True)
    if "ecol_load_hiperf_detail" not in wb.sheetnames:
        return
    ws = wb["ecol_load_hiperf_detail"]
    rows = ws.iter_rows(values_only=True)
    try:
        headers = [normalize_header(cell) for cell in next(rows)]
    except StopIteration:
        return

    index = {name: idx for idx, name in enumerate(headers)}
    step_col = index.get("场景步骤id")
    symbol_col = index.get("符号Symbol")
    instr_col = index.get("指令数")
    total_instr_col = index.get("Total指令数")
    proc_col = index.get("进程名")
    thread_col = index.get("线程名")
    if step_col is None:
        return

    top_by_step: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        step_id = as_int(row[step_col])
        if step_id is None:
            continue
        record = {
            "process": normalize_header(row[proc_col]) if proc_col is not None else "",
            "thread": normalize_header(row[thread_col]) if thread_col is not None else "",
            "symbol": normalize_header(row[symbol_col]) if symbol_col is not None else "",
            "instruction_count": as_int(row[instr_col]) if instr_col is not None else None,
            "total_instruction_count": as_int(row[total_instr_col]) if total_instr_col is not None else None,
        }
        metric = record["total_instruction_count"] or record["instruction_count"] or 0
        if metric <= 0:
            continue
        top_by_step.setdefault(str(step_id), []).append(record)

    for step_id, records in top_by_step.items():
        records.sort(
            key=lambda item: item.get("total_instruction_count") or item.get("instruction_count") or 0,
            reverse=True,
        )
        step = scenario["steps"].setdefault(step_id, new_step(int(step_id)))
        step["hiperf"]["top_symbols"] = records[:10]


def extract_component_scale(step_name: str) -> Optional[int]:
    match = re.search(r"(\d+)\s*个\s*组件", step_name)
    if match:
        return int(match.group(1))
    return None


def add_baseline_ratios(scenario: Dict[str, Any]) -> None:
    steps = scenario.get("steps", {})
    baseline = steps.get("1")
    if not baseline:
        return

    ratio_metrics = [
        ("memory", "pss_kb_max"),
        ("memory", "rss_kb_max"),
        ("memory", "private_clean_kb_max"),
        ("trace", "htrace_size_bytes"),
        ("hiperf", "app_count"),
    ]
    for step_id, step in steps.items():
        if step_id == "1":
            continue
        step.setdefault("relative_to_step1", {})
        for group, metric in ratio_metrics:
            baseline_value = baseline.get(group, {}).get(metric)
            current_value = step.get(group, {}).get(metric)
            if not baseline_value or current_value is None:
                continue
            step["relative_to_step1"].setdefault(group, {})[f"{metric}_ratio"] = round(
                float(current_value) / float(baseline_value),
                4,
            )


def build_scenario_from_dirs(root: Path, scenarios: Dict[str, Dict[str, Any]]) -> None:
    for scenario_dir in find_scenario_dirs(root):
        base_name = re.sub(r"_round\d+$", "", scenario_dir.name)
        scenario = scenarios.setdefault(base_name, {"scene": base_name, "steps": {}})
        scenario.setdefault("source_dirs", []).append(str(scenario_dir))
        merge_steps_json(scenario, scenario_dir)
        merge_ui_features(scenario, scenario_dir)
        merge_memory_features(scenario, scenario_dir)
        merge_trace_log_features(scenario, scenario_dir)
        merge_report_workbook_features(scenario, scenario_dir)

    for scenario in scenarios.values():
        for step in scenario["steps"].values():
            scale = extract_component_scale(step.get("step_name", ""))
            if scale is not None:
                step.setdefault("ui", {})["component_scale_from_name"] = scale
        add_baseline_ratios(scenario)


def extract_features(report_root: Path) -> Dict[str, Any]:
    scenarios = read_summary_pivot(report_root)
    build_scenario_from_dirs(report_root, scenarios)
    return {
        "report_root": str(report_root),
        "scenarios": scenarios,
    }
