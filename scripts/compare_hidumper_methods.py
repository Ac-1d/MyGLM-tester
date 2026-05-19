#!/usr/bin/env python3
"""Compare hidumper data capture strategies for HarmonyOS devices.

This script automates the three capture methods mentioned in
`docs/image_size_misuse.md` and records speed + data completeness metrics.

Usage example (device connected via USB/WiFi):

```
python scripts/compare_hidumper_methods.py \
  --bundle cn.damai.hongmeng \
  --ability EntryAbility \
  --iterations 5 \
  --device-id YOUR_DEVICE_ID
```

Results (raw dumps + JSON + Markdown) are written under `analysis/` by default.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import string
import subprocess
import time
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

from phone_agent.hdc.connection import _run_hdc_command
from phone_agent.hdc.hidumper import (
    get_focus_window_id,
    start_dump_focus_window_tree_to_device,
    wait_and_pull_device_file,
)


def _hdc_prefix(device_id: str | None) -> list[str]:
    if device_id:
        return ["hdc", "-t", device_id]
    return ["hdc"]


def _rand_id(prefix: str) -> str:
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    return f"{prefix}_{suffix}"


def _run(cmd: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess:
    return _run_hdc_command(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout)


@dataclass
class CaptureResult:
    method: str
    iteration: int
    success: bool
    duration_s: float
    window_id: str | None
    bytes: int
    lines: int
    node_count: int
    image_nodes: int
    output_path: str | None
    error: str | None = None
    extra: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.extra is None:
            data.pop("extra", None)
        return data


def _analyze_text(content: str) -> tuple[int, int, int]:
    text = content or ""
    return len(text.encode("utf-8")), text.count("\n") + 1 if text else 0, len(re.findall(r"NodeId", text))


def _count_image_nodes(content: str) -> int:
    return len(re.findall(r"name\s*:\s*Image", content or ""))


def _write_file(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")


def _recv_file(device_id: str | None, remote: str, local: Path, *, timeout: int = 60) -> bool:
    local.parent.mkdir(parents=True, exist_ok=True)
    result = _run(_hdc_prefix(device_id) + ["file", "recv", remote, str(local)], timeout=timeout)
    return result.returncode == 0 and local.exists() and local.stat().st_size > 0


def run_method_redirect(
    *,
    iteration: int,
    device_id: str | None,
    window_id: str | None,
    local_dir: Path,
    timeout: int,
) -> CaptureResult:
    start = time.perf_counter()
    label = f"method1_iter{iteration:02d}.txt"
    local_path = local_dir / label

    if not window_id:
        return CaptureResult(
            method="redirect",
            iteration=iteration,
            success=False,
            duration_s=0.0,
            window_id=None,
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=None,
            error="focus_window_not_found",
        )

    cmd = _hdc_prefix(device_id) + [
        "shell",
        "hidumper",
        "-s",
        "WindowManagerService",
        "-a",
        f"-w {window_id} -default",
    ]

    local_dir.mkdir(parents=True, exist_ok=True)
    with local_path.open("w", encoding="utf-8") as fp:
        try:
            result = subprocess.run(
                cmd,
                stdout=fp,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return CaptureResult(
                method="redirect",
                iteration=iteration,
                success=False,
                duration_s=time.perf_counter() - start,
                window_id=window_id,
                bytes=0,
                lines=0,
                node_count=0,
                image_nodes=0,
                output_path=str(local_path),
                error=f"timeout_{timeout}s",
            )

    if result.returncode != 0:
        return CaptureResult(
            method="redirect",
            iteration=iteration,
            success=False,
            duration_s=time.perf_counter() - start,
            window_id=window_id,
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=str(local_path),
            error=f"hdc_exit_{result.returncode}",
            extra={"stderr": (result.stderr or "").strip()[-200:]},
        )

    text = local_path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        return CaptureResult(
            method="redirect",
            iteration=iteration,
            success=False,
            duration_s=time.perf_counter() - start,
            window_id=window_id,
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=str(local_path),
            error="empty_output",
        )

    size_bytes, lines, nodes = _analyze_text(text)
    images = _count_image_nodes(text)
    return CaptureResult(
        method="redirect",
        iteration=iteration,
        success=True,
        duration_s=time.perf_counter() - start,
        window_id=window_id,
        bytes=size_bytes,
        lines=lines,
        node_count=nodes,
        image_nodes=images,
        output_path=str(local_path),
    )


def run_method_stdout(
    *,
    iteration: int,
    device_id: str | None,
    window_id: str | None,
    timeout: int,
) -> CaptureResult:
    start = time.perf_counter()
    if not window_id:
        return CaptureResult(
            method="stdout",
            iteration=iteration,
            success=False,
            duration_s=0.0,
            window_id=None,
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=None,
            error="focus_window_not_found",
        )

    cmd = _hdc_prefix(device_id) + [
        "shell",
        "hidumper",
        "-s",
        "WindowManagerService",
        "-a",
        f"-w {window_id} -default",
    ]
    result = _run(cmd, timeout=timeout)
    duration = time.perf_counter() - start
    text = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0 or not text.strip():
        return CaptureResult(
            method="stdout",
            iteration=iteration,
            success=False,
            duration_s=duration,
            window_id=window_id,
            bytes=len(text.encode("utf-8")),
            lines=text.count("\n"),
            node_count=0,
            image_nodes=0,
            output_path=None,
            error=f"hdc_exit_{result.returncode}",
        )

    size_bytes, lines, nodes = _analyze_text(text)
    images = _count_image_nodes(text)
    return CaptureResult(
        method="stdout",
        iteration=iteration,
        success=True,
        duration_s=duration,
        window_id=window_id,
        bytes=size_bytes,
        lines=lines,
        node_count=nodes,
        image_nodes=images,
        output_path=None,
    )


def run_method_zip(
    *,
    iteration: int,
    device_id: str | None,
    remote_dir: str,
    local_dir: Path,
    timeout: int,
) -> CaptureResult:
    start = time.perf_counter()
    label = f"method3_iter{iteration:02d}"
    zip_local = local_dir / f"{label}.zip"
    txt_local = local_dir / f"{label}.txt"

    details: dict[str, Any] = {}
    result = start_dump_focus_window_tree_to_device(
        device_id=device_id,
        remote_dir=remote_dir,
        name_prefix=label,
        timeout_s=timeout,
        background=False,
        details=details,
    )
    if not result:
        return CaptureResult(
            method="zip",
            iteration=iteration,
            success=False,
            duration_s=time.perf_counter() - start,
            window_id=details.get("window_id"),
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=None,
            error=f"zip_start_failed:{details.get('error', 'unknown')}",
            extra=details,
        )

    window_id, remote_zip = result
    pulled = wait_and_pull_device_file(
        device_id=device_id,
        remote_path=remote_zip,
        local_path=str(zip_local),
        timeout_s=max(30, timeout),
        details=details,
    )
    _run(_hdc_prefix(device_id) + ["shell", "rm", "-f", remote_zip])
    if not pulled:
        return CaptureResult(
            method="zip",
            iteration=iteration,
            success=False,
            duration_s=time.perf_counter() - start,
            window_id=window_id,
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=str(zip_local),
            error=f"pull_failed:{details.get('error', 'unknown')}",
            extra=details,
        )

    try:
        with zipfile.ZipFile(zip_local, "r") as zf:
            txt_name = None
            for candidate in zf.namelist():
                if candidate.endswith("log.txt"):
                    txt_name = candidate
                    break
            if not txt_name:
                txt_name = zf.namelist()[0]
            data = zf.read(txt_name).decode("utf-8", errors="replace")
            _write_file(txt_local, data)
            size_bytes, lines, nodes = _analyze_text(data)
            images = _count_image_nodes(data)
    except Exception as exc:
        return CaptureResult(
            method="zip",
            iteration=iteration,
            success=False,
            duration_s=time.perf_counter() - start,
            window_id=window_id,
            bytes=0,
            lines=0,
            node_count=0,
            image_nodes=0,
            output_path=str(zip_local),
            error=f"zip_parse_failed:{exc}",
            extra=details,
        )

    return CaptureResult(
        method="zip",
        iteration=iteration,
        success=True,
        duration_s=time.perf_counter() - start,
        window_id=window_id,
        bytes=size_bytes,
        lines=lines,
        node_count=nodes,
        image_nodes=images,
        output_path=str(txt_local),
    )


def launch_app(bundle: str, ability: str, *, device_id: str | None, wait_s: float) -> None:
    cmd = _hdc_prefix(device_id) + ["shell", "aa", "start", "-b", bundle, "-a", ability]
    _run(cmd, timeout=15)
    if wait_s > 0:
        time.sleep(wait_s)


def summarize(results: list[CaptureResult]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    by_method: dict[str, list[CaptureResult]] = {}
    for r in results:
        by_method.setdefault(r.method, []).append(r)
    for method, rows in by_method.items():
        successes = [r for r in rows if r.success]
        durations = [r.duration_s for r in successes]
        out[method] = {
            "runs": len(rows),
            "successes": len(successes),
            "success_rate": round(len(successes) / len(rows), 3) if rows else 0.0,
            "avg_duration_s": round(statistics.mean(durations), 3) if durations else None,
            "p90_duration_s": round(statistics.quantiles(durations, n=10)[8], 3) if len(durations) >= 10 else (round(statistics.median(durations), 3) if durations else None),
            "avg_bytes": int(statistics.mean([r.bytes for r in successes])) if successes else 0,
            "avg_lines": int(statistics.mean([r.lines for r in successes])) if successes else 0,
            "avg_node_count": int(statistics.mean([r.node_count for r in successes])) if successes else 0,
            "avg_image_nodes": round(statistics.mean([r.image_nodes for r in successes]), 2) if successes else 0.0,
        }
    return out


def write_report(out_dir: Path, args: argparse.Namespace, all_results: list[CaptureResult]) -> None:
    summary = summarize(all_results)
    data = {
        "args": vars(args),
        "summary": summary,
        "results": [r.to_dict() for r in all_results],
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (out_dir / "data").mkdir(parents=True, exist_ok=True)
    (out_dir / "data" / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    md: list[str] = []
    md.append("# Hidumper Capture Comparison Report")
    md.append("")
    md.append(f"- device_id: `{args.device_id or 'default'}`")
    md.append(f"- bundle: `{args.bundle}` ability=`{args.ability}`")
    md.append(f"- iterations per method: {args.iterations}")
    md.append(f"- generated_at: {data['generated_at']}")
    md.append("")
    md.append("## Summary")
    md.append("")
    md.append("| method | success_rate | avg_duration_s | avg_bytes | avg_lines | avg_node_count | avg_image_nodes |")
    md.append("|---|---:|---:|---:|---:|---:|---:|")
    for method in ("redirect", "stdout", "zip"):
        stats = summary.get(method) or {}
        md.append(
            "| {m} | {sr:.2f} | {ad} | {ab} | {al} | {an} | {ai} |".format(
                m=method,
                sr=stats.get("success_rate", 0.0),
                ad=stats.get("avg_duration_s", "-"),
                ab=stats.get("avg_bytes", "-"),
                al=stats.get("avg_lines", "-"),
                an=stats.get("avg_node_count", "-"),
                ai=stats.get("avg_image_nodes", "-"),
            )
        )
    md.append("")
    md.append("## Detailed Results")
    md.append("")
    md.append("| iter | method | success | duration_s | bytes | lines | nodes | image_nodes | window_id | error | output_path |")
    md.append("|---:|---|:---:|---:|---:|---:|---:|---:|---|---|---|")
    for r in all_results:
        md.append(
            f"| {r.iteration} | {r.method} | {'✅' if r.success else '❌'} | {r.duration_s:.3f} | {r.bytes} | {r.lines} | {r.node_count} | {r.image_nodes} | {r.window_id or '-'} | {r.error or '-'} | {r.output_path or '-'} |"
        )
    md.append("")
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Benchmark hidumper capture methods.")
    ap.add_argument("--bundle", default="cn.damai.hongmeng", help="Bundle name to launch before capture")
    ap.add_argument("--ability", default="EntryAbility", help="Ability name for the bundle")
    ap.add_argument("--device-id", default=None, help="Optional hdc device id (matches `hdc list targets`)")
    ap.add_argument("--iterations", type=int, default=5, help="Runs per method")
    ap.add_argument("--out-dir", default=None, help="Output directory (default analysis/hidumper_compare_<ts>)")
    ap.add_argument("--pre-wait", type=float, default=4.0, help="Seconds to wait after launching the app each iteration")
    ap.add_argument("--timeout", type=int, default=60, help="Per-command timeout seconds")
    ap.add_argument("--remote-tmp", default="/data/local/tmp/hidumper_compare", help="Remote dir for temp files")
    ap.add_argument("--skip-launch", action="store_true", help="Do not start the bundle (assume already foreground)")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out_dir or f"analysis/hidumper_compare_{ts}").resolve()
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    results: list[CaptureResult] = []
    for iteration in range(1, args.iterations + 1):
        print(f"[iteration {iteration}] starting")
        if not args.skip_launch:
            print(f"  launching bundle {args.bundle} ability {args.ability}")
            launch_app(args.bundle, args.ability, device_id=args.device_id, wait_s=max(0.0, args.pre_wait))

        window_id = get_focus_window_id(device_id=args.device_id, timeout=min(args.timeout, 15))
        print(f"  focus window id: {window_id or 'UNKNOWN'}")

        res1 = run_method_redirect(
            iteration=iteration,
            device_id=args.device_id,
            window_id=window_id,
            local_dir=raw_dir,
            timeout=args.timeout,
        )
        results.append(res1)
        print(f"    method redirect success={res1.success} duration={res1.duration_s:.3f}s")

        res2 = run_method_stdout(
            iteration=iteration,
            device_id=args.device_id,
            window_id=window_id,
            timeout=args.timeout,
        )
        results.append(res2)
        print(f"    method stdout success={res2.success} duration={res2.duration_s:.3f}s")

        res3 = run_method_zip(
            iteration=iteration,
            device_id=args.device_id,
            remote_dir=args.remote_tmp,
            local_dir=raw_dir,
            timeout=args.timeout,
        )
        results.append(res3)
        print(f"    method zip success={res3.success} duration={res3.duration_s:.3f}s")

    write_report(out_dir, args, results)
    print(f"Report written to {out_dir/'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
