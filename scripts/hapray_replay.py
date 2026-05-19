#!/usr/bin/env python3
"""Run Hapray perf test and stream results, then parse performance report.

Usage:
    python scripts/hapray_replay.py \
        --run-dir "docs/deploy/web_runs/<runId>" \
        --hapray-dir "C:\\Users\\32685\\Desktop\\ArkAnalyzer-HapRay\\perf_testing" \
        --testcase PerfLoad_xhs \
        --memory

Output: NDJSON stream to stdout.
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WslPath:
    distro: str
    linux_path: str


@dataclass(frozen=True)
class HaprayCommand:
    cmd: list[str]
    cwd: str | None
    python_display: str
    hapray_dir_display: str


def emit(obj: dict) -> None:
    try:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except BrokenPipeError:
        raise SystemExit(0)


def find_latest_report_dir(report_root: Path) -> Path | None:
    """Find the most recent report directory under report_root."""
    if not report_root.exists():
        return None
    dirs = sorted(
        (d for d in report_root.iterdir() if d.is_dir()),
        key=lambda d: d.stat().st_mtime,
        reverse=True,
    )
    if not dirs:
        return None
    latest = dirs[0]
    # The report dir contains a testcase subdir — find it
    subdirs = sorted(
        (d for d in latest.iterdir() if d.is_dir()),
        key=lambda d: d.stat().st_mtime,
        reverse=True,
    )
    return subdirs[0] if subdirs else latest


def parse_report(report_dir: Path) -> dict:
    """Parse Hapray performance report into a structured dict."""
    result = {
        "report_path": str(report_dir),
        "test_info": None,
        "summary": None,
        "steps": [],
        "perf": None,
        "memory_traces": [],
    }

    # testInfo.json — app/device metadata
    test_info_file = report_dir / "testInfo.json"
    if test_info_file.exists():
        try:
            result["test_info"] = json.loads(test_info_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # report_data.json — test summary (total time, pass rate)
    report_data_file = report_dir / "report_data.json"
    if report_data_file.exists():
        try:
            result["summary"] = json.loads(report_data_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # steps.json — step names and descriptions
    steps_file = report_dir / "steps.json"
    if steps_file.exists():
        try:
            result["steps"] = json.loads(steps_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # hiperf/perf.json — CPU/FPS data (optional)
    perf_file = report_dir / "hiperf" / "perf.json"
    if perf_file.exists():
        try:
            result["perf"] = json.loads(perf_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # htrace/stepN/trace.htrace — memory trace per step
    htrace_dir = report_dir / "htrace"
    if htrace_dir.exists():
        step_dirs = sorted(
            (d for d in htrace_dir.iterdir() if d.is_dir()),
            key=lambda d: d.name,
        )
        memory_traces = []
        for sd in step_dirs:
            trace_file = sd / "trace.htrace"
            memory_traces.append({
                "step": sd.name,
                "exists": trace_file.exists(),
                "size_bytes": trace_file.stat().st_size if trace_file.exists() else 0,
            })
        result["memory_traces"] = memory_traces

    return result


def persist_replay_report(run_dir: Path, report: dict) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    output_path = run_dir / "hapray_replay_report.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output_path


def patch_hapray_json_device_label(json_path: Path, device_label: str | None) -> None:
    if not device_label:
        return

    try:
        config = json.loads(json_path.read_text(encoding="utf-8"))
        environment = config.get("environment")
        if isinstance(environment, list) and environment:
            first = environment[0]
            if isinstance(first, dict) and first.get("type") == "device":
                first["label"] = device_label
                json_path.write_text(json.dumps(config, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
                emit({"type": "stdout", "message": f"Patched {json_path} device label -> {device_label}"})
    except Exception as e:
        emit({"type": "stderr", "message": f"Failed to patch device label for {json_path}: {e}"})


def copy_scripts_to_hapray(
    run_dir: Path,
    hapray_root: Path,
    testcase: str,
    device_label: str | None = None,
) -> list[Path]:
    """Copy PerfLoad_*.py and *.json to hapray/testcases/autoglm/."""
    autoglm_dir = hapray_root / "hapray" / "testcases" / "autoglm"
    autoglm_dir.mkdir(parents=True, exist_ok=True)

    copied = []
    for pattern in [f"{testcase}.py", f"{testcase}.json"]:
        src = run_dir / pattern
        dst = autoglm_dir / pattern
        if src.exists():
            shutil.copy2(src, dst)
            if dst.suffix == ".json":
                patch_hapray_json_device_label(dst, device_label)
            copied.append(str(dst))
            emit({"type": "stdout", "message": f"Copied {src} -> {dst}"})
    return copied


def wsl_unc_to_linux_path(path_text: str) -> WslPath | None:
    """Convert a Windows WSL UNC path to a distro name and Linux path."""
    normalized = str(path_text).replace("/", "\\")
    prefixes = ("\\\\wsl.localhost\\", "\\\\wsl$\\")
    for prefix in prefixes:
        if not normalized.lower().startswith(prefix.lower()):
            continue

        rest = normalized[len(prefix):]
        parts = [part for part in rest.split("\\") if part]
        if len(parts) < 2:
            return None

        distro = parts[0]
        linux_path = "/" + "/".join(parts[1:])
        return WslPath(distro=distro, linux_path=linux_path)

    return None


def path_exists_or_link(path: Path) -> bool:
    return path.exists() or os.path.lexists(str(path))


def find_venv_python(hapray_root: Path) -> Path:
    """Find venv Python executable under hapray_root."""
    candidates = [
        hapray_root / ".venv" / "Scripts" / "python.exe",
        hapray_root / "hapray" / ".venv" / "Scripts" / "python.exe",
        hapray_root / ".venv" / "bin" / "python",
        hapray_root / "hapray" / ".venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if path_exists_or_link(candidate):
            return candidate
    raise FileNotFoundError(f"venv Python not found under {hapray_root}")


def build_hapray_command(
    hapray_root: Path,
    venv_python: Path,
    testcase: str,
    memory: bool,
) -> HaprayCommand:
    base_args = [
        "-m",
        "scripts.main",
        "perf",
        "--run_testcases",
        testcase,
        "--round",
        "1",
    ]
    if memory:
        base_args.append("--memory")

    root_wsl = wsl_unc_to_linux_path(str(hapray_root))
    python_wsl = wsl_unc_to_linux_path(str(venv_python))
    if root_wsl and python_wsl:
        shell_command = shlex.join([python_wsl.linux_path, *base_args])
        cmd = [
            "wsl.exe",
            "-d",
            root_wsl.distro,
            "--cd",
            root_wsl.linux_path,
            "--",
            "bash",
            "-ic",
            f"exec {shell_command}",
        ]
        return HaprayCommand(
            cmd=cmd,
            cwd=None,
            python_display=python_wsl.linux_path,
            hapray_dir_display=f"{root_wsl.linux_path}/hapray",
        )

    cmd = [str(venv_python), *base_args]
    return HaprayCommand(
        cmd=cmd,
        cwd=str(hapray_root),
        python_display=str(venv_python),
        hapray_dir_display=str(hapray_root / "hapray"),
    )


def run_text_command(cmd: list[str], cwd: str | None = None) -> str:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return proc.stdout.strip()


def build_wsl_shell_command(hapray_root: Path, shell_command: str) -> list[str] | None:
    root_wsl = wsl_unc_to_linux_path(str(hapray_root))
    if not root_wsl:
        return None
    return [
        "wsl.exe",
        "-d",
        root_wsl.distro,
        "--cd",
        root_wsl.linux_path,
        "--",
        "bash",
        "-ic",
        shell_command,
    ]


def detect_device_label(hapray_root: Path) -> str | None:
    query = "hdc shell param get const.product.devicetype"
    wsl_cmd = build_wsl_shell_command(hapray_root, query)
    if wsl_cmd:
        output = run_text_command(wsl_cmd)
    else:
        output = run_text_command(["hdc", "shell", "param", "get", "const.product.devicetype"])

    label = output.splitlines()[0].strip() if output else ""
    return label or None


def start_hapray_process(command: HaprayCommand) -> subprocess.Popen:
    return subprocess.Popen(
        command.cmd,
        cwd=command.cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )


def main():
    parser = argparse.ArgumentParser(description="Run Hapray perf test and parse report")
    parser.add_argument("--run-dir", required=True, help="Run directory containing generated PerfLoad_*.py/*.json")
    parser.add_argument("--hapray-dir", required=True, help="Hapray perf_testing root directory")
    parser.add_argument("--testcase", required=True, help="Testcase name, e.g. PerfLoad_xhs")
    parser.add_argument("--memory", action="store_true", help="Collect memory data")
    args = parser.parse_args()

    hapray_root = Path(args.hapray_dir)  # perf_testing root
    hapray_exe_dir = hapray_root / "hapray"  # where Hapray is run from
    if not hapray_exe_dir.exists():
        emit({"type": "error", "message": f"Hapray dir not found: {hapray_exe_dir}"})
        return 1

    run_dir = Path(args.run_dir)

    device_label = detect_device_label(hapray_root)
    if device_label:
        emit({"type": "stdout", "message": f"Detected device label: {device_label}"})

    # Copy scripts to hapray/testcases/autoglm/
    copied = copy_scripts_to_hapray(run_dir, hapray_root, args.testcase, device_label=device_label)
    if not copied:
        emit({"type": "error", "message": f"No script files found for testcase {args.testcase} in {run_dir}"})
        return 1

    # Find venv Python
    try:
        venv_python = find_venv_python(hapray_root)
    except FileNotFoundError as e:
        emit({"type": "error", "message": str(e)})
        return 1

    command = build_hapray_command(hapray_root, venv_python, args.testcase, args.memory)

    emit({
        "type": "start",
        "testcase": args.testcase,
        "hapray_dir": command.hapray_dir_display,
        "python": command.python_display,
        "message": " ".join(command.cmd),
    })

    # Execute hapray 
    try:
        proc = start_hapray_process(command)
    except Exception as e:
        emit({"type": "error", "message": f"Failed to start process: {e}"})
        return 1

    for line in proc.stdout:
        line = line.strip()
        if line:
            emit({"type": "stdout", "message": line})

    proc.wait()
    return_code = proc.returncode

    if return_code != 0:
        stderr = proc.stderr.read() if proc.stderr else ""
        emit({"type": "error", "message": f"Hapray exited with code {return_code}", "stderr": stderr})
        return 1

    # Parse report (under hapray_root/reports/)
    report_root = hapray_root / "reports"
    if not report_root.exists():
        emit({"type": "done", "success": False, "error": "No report directory found"})
        return 0

    latest = find_latest_report_dir(report_root)
    if not latest:
        emit({"type": "done", "success": False, "error": "No report subdirectory found"})
        return 0

    report_data = parse_report(latest)
    persist_replay_report(run_dir, report_data)
    emit({"type": "done", "success": True, "report": report_data})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
