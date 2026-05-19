#!/usr/bin/env python3
"""
Stream PhoneAgent execution as NDJSON for web UIs.

This script runs a single task and prints one JSON object per line to stdout.
Each "step" event includes a screenshot as base64 (PNG) plus the chosen action.

Typical usage (invoked by a web server):
  python scripts/web_run_task.py --device-type hdc --task "打开美团搜索火锅"
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any


_EMIT_LOCK = threading.Lock()


def ensure_repo_on_syspath() -> None:
    # When executed as `python scripts/web_run_task.py`, sys.path[0] is `scripts/`.
    # Ensure repo root is importable so local `phone_agent/` is used.
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def load_dotenv(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export ") :].lstrip()
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception:
        return


def emit(obj: dict[str, Any]) -> None:
    try:
        with _EMIT_LOCK:
            sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    except BrokenPipeError:
        # Consumer closed the pipe (e.g., HTTP client disconnected).
        raise SystemExit(0)


def now_ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run a PhoneAgent task and stream NDJSON events.")
    p.add_argument("--base-url", default=os.getenv("PHONE_AGENT_BASE_URL", ""))
    p.add_argument("--model", default=os.getenv("PHONE_AGENT_MODEL", "autoglm-phone-9b"))
    p.add_argument("--apikey", default=os.getenv("PHONE_AGENT_API_KEY", "EMPTY"))
    p.add_argument("--device-type", choices=["adb", "hdc"], default=os.getenv("PHONE_AGENT_DEVICE_TYPE", "hdc"))
    p.add_argument("--device-id", default=os.getenv("PHONE_AGENT_DEVICE_ID"))
    p.add_argument("--lang", choices=["cn", "en"], default=os.getenv("PHONE_AGENT_LANG", "cn"))
    p.add_argument("--max-steps", type=int, default=int(os.getenv("PHONE_AGENT_MAX_STEPS", "12")))
    p.add_argument("--delay-s", type=float, default=float(os.getenv("PHONE_AGENT_DELAY_S", "0")))
    p.add_argument("--image-size-analyze", action="store_true", help="Enable HDC Image size misuse detection.")
    p.add_argument("--no-image-size-analyze", action="store_true", help="Disable HDC Image size misuse detection.")
    p.add_argument(
        "--image-size-excess-mb",
        type=float,
        default=float(os.getenv("PHONE_AGENT_IMAGE_SIZE_EXCESS_MB", "0.1")),
        help="Excess memory threshold in MB (default 0.1).",
    )
    p.add_argument(
        "--image-size-max-issues",
        type=int,
        default=int(os.getenv("PHONE_AGENT_IMAGE_SIZE_MAX_ISSUES", "20")),
        help="Max issues to emit per step (default 20).",
    )
    p.add_argument(
        "--image-size-hidumper-timeout-s",
        type=int,
        default=int(os.getenv("PHONE_AGENT_IMAGE_SIZE_HIDUMPER_TIMEOUT_S", "60")),
        help="Hidumper timeout seconds (default 60).",
    )
    p.add_argument(
        "--run-dir",
        default=os.getenv("PHONE_AGENT_RUN_DIR", ""),
        help="Optional run dir to persist per-step artifacts (dump/issues/analysis).",
    )
    p.add_argument("--task", required=True)
    return p.parse_args()


def get_screen_resolution(device_id: str | None = None) -> tuple[int, int]:
    """Get screen resolution via hdc shell hidumper."""
    try:
        from phone_agent.device_factory import get_device_factory
        factory = get_device_factory()
        # Use the module's underlying hdc shell to run the command
        if hasattr(factory, "module") and hasattr(factory.module, "shell"):
            output = factory.module.shell(device_id, "hidumper -s DisplayManagerService -a -a")
        else:
            import subprocess
            cmd = ["hdc"]
            if device_id:
                cmd.extend(["-t", device_id])
            cmd.extend(["shell", "hidumper", "-s", "DisplayManagerService", "-a", "-a"])
            output = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout

        # Parse Bounds<L,T,W,H>: line
        match = re.search(r"Bounds<L,T,W,H>:\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", output)
        if match:
            return int(match.group(3)), int(match.group(4))
    except Exception:
        pass
    return 1084, 2412  # fallback


def main() -> int:
    load_dotenv(".env")
    ensure_repo_on_syspath()
    args = parse_args()

    model_timeout_s = float(os.getenv("PHONE_AGENT_MODEL_TIMEOUT_S", "120"))

    run_dir: Path | None = Path(args.run_dir).expanduser() if str(args.run_dir).strip() else None
    files_dir: Path | None = (run_dir / "files") if run_dir else None
    image_size_summary_path: Path | None = (run_dir / "image_size_summary.json") if run_dir else None
    image_size_summary: dict[str, Any] | None = None
    image_size_all_issues_path: Path | None = (run_dir / "image_size_all_issues.json") if run_dir else None
    image_size_all_issues: list[dict[str, Any]] | None = [] if run_dir else None
    image_size_seen_path: Path | None = (files_dir / "image_size_seen.json") if files_dir else None
    seen_issue_keys: set[str] = set()
    seen_images: dict[str, dict[str, Any]] = {}
    image_size_lock = threading.Lock()

    if not args.base_url:
        emit(
            {
                "type": "error",
                "ts": now_ts(),
                "message": "Missing base_url. Set PHONE_AGENT_BASE_URL in .env or pass --base-url.",
            }
        )
        return 2

    # Import after env is loaded.
    from openai import OpenAI

    import ast

    from phone_agent.actions.handler import ActionHandler
    from phone_agent.actions.handler import finish as finish_action
    from phone_agent.config import get_system_prompt
    from phone_agent.device_factory import DeviceType, get_device_factory, set_device_type
    from phone_agent.hdc import list_devices as hdc_list_devices
    from phone_agent.hdc import set_hdc_verbose
    from phone_agent.model.client import MessageBuilder

    if args.device_type == "hdc":
        set_device_type(DeviceType.HDC)
        # Keep stdout clean for NDJSON.
        set_hdc_verbose(False)
    else:
        set_device_type(DeviceType.ADB)

    device_id = args.device_id
    if not device_id:
        if args.device_type == "hdc":
            devices = hdc_list_devices()
            if not devices:
                emit(
                    {
                        "type": "error",
                        "ts": now_ts(),
                        "message": "No HDC devices found (hdc list targets is empty).",
                    }
                )
                return 2
            device_id = devices[0].device_id
        else:
            # For ADB path: let device_factory auto-detect if supported.
            device_id = None

    meta = {
        "ts": now_ts(),
        "base_url": args.base_url,
        "model": args.model,
        "device_type": args.device_type,
        "device_id": device_id,
        "lang": args.lang,
        "max_steps": args.max_steps,
        "delay_s": args.delay_s,
    }

    image_size_env = os.getenv("PHONE_AGENT_IMAGE_SIZE_ANALYZE", "").strip().lower()
    image_size_default = (
        True
        if args.device_type == "hdc" and image_size_env in ("", "1", "true", "yes", "on")
        else image_size_env in ("1", "true", "yes", "on")
    )
    image_size_enabled = (
        False
        if args.no_image_size_analyze
        else True
        if args.image_size_analyze
        else image_size_default
    )
    meta["image_size_analyze"] = image_size_enabled
    meta["image_size_excess_mb"] = args.image_size_excess_mb

    if image_size_summary_path:
        image_size_summary = {
            "created_at": now_ts(),
            "task": args.task,
            "device_type": args.device_type,
            "device_id": device_id,
            "image_size_analyze": image_size_enabled,
            "excess_mb_threshold": args.image_size_excess_mb,
            "steps": [],
            "total_issues": 0,
            "total_excess_mb": 0.0,
        }
        try:
            image_size_summary_path.write_text(
                json.dumps(image_size_summary, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            image_size_summary = None
            image_size_all_issues = None
    if image_size_all_issues_path and image_size_all_issues is not None:
        try:
            image_size_all_issues_path.write_text(
                json.dumps(image_size_all_issues, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            image_size_all_issues = None
    if image_size_seen_path:
        try:
            image_size_seen_path.write_text("[]\n", encoding="utf-8")
        except Exception:
            image_size_seen_path = None

    # Collect screen resolution via HDC
    screen_width, screen_height = get_screen_resolution(device_id)
    meta["screen_width"] = screen_width
    meta["screen_height"] = screen_height

    emit({"type": "start", "meta": meta})

    client = OpenAI(base_url=args.base_url, api_key=args.apikey, timeout=90.0)
    system_prompt = get_system_prompt(args.lang)

    device_factory = get_device_factory()

    # Go back to home screen before starting the task
    device_factory.home(device_id)

    action_handler = ActionHandler(
        device_id=device_id,
        confirmation_callback=lambda _msg: False,
        takeover_callback=lambda msg: emit({"type": "takeover", "ts": now_ts(), "message": msg}),
    )

    context: list[dict[str, Any]] = [MessageBuilder.create_system_message(system_prompt)]

    def split_thinking_action(raw: str) -> tuple[str, str]:
        raw = raw or ""
        if "finish(message=" in raw:
            thinking_part, rest = raw.split("finish(message=", 1)
            return thinking_part.strip(), "finish(message=" + rest.strip()
        if "do(action=" in raw:
            thinking_part, rest = raw.split("do(action=", 1)
            return thinking_part.strip(), "do(action=" + rest.strip()
        return "", raw.strip()

    def parse_action_silent(raw: str) -> tuple[str, dict[str, Any]]:
        thinking, response = split_thinking_action(raw)
        if response.startswith('do(action="Type"') or response.startswith('do(action="Type_Name"'):
            text = response.split("text=", 1)[1][1:-2]
            return thinking, {"_metadata": "do", "action": "Type", "text": text}
        if response.startswith("do"):
            response_escaped = (
                response.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
            )
            tree = ast.parse(response_escaped, mode="eval")
            if not isinstance(tree.body, ast.Call):
                raise ValueError("Expected a function call")
            action: dict[str, Any] = {"_metadata": "do"}
            for keyword in tree.body.keywords:
                key = keyword.arg
                value = ast.literal_eval(keyword.value)
                action[key] = value
            return thinking, action
        if response.startswith("finish"):
            return thinking, {"_metadata": "finish", "message": response.replace("finish(message=", "")[1:-2]}
        raise ValueError(f"Failed to parse action: {response}")

    def build_user_message(is_first: bool, user_task: str | None = None) -> tuple[dict[str, Any], Any]:
        screenshot = device_factory.get_screenshot(device_id)
        current_app = device_factory.get_current_app(device_id)

        if getattr(screenshot, "is_sensitive", False):
            return (
                MessageBuilder.create_user_message(
                    text="SENSITIVE_SCREEN",
                    image_base64=screenshot.base64_data,
                ),
                {"screenshot": screenshot, "current_app": current_app},
            )

        if is_first:
            screen_info = MessageBuilder.build_screen_info(current_app)
            text_content = f"{user_task}\n\n{screen_info}"
        else:
            screen_info = MessageBuilder.build_screen_info(current_app)
            text_content = f"** Screen Info **\n\n{screen_info}"

        return (
            MessageBuilder.create_user_message(
                text=text_content, image_base64=screenshot.base64_data
            ),
            {"screenshot": screenshot, "current_app": current_app},
        )

    finished = False
    final_message = ""
    step_index = 0

    def call_model(messages: list[dict[str, Any]]) -> str:
        completion = client.chat.completions.create(
            messages=messages,
            model=args.model,
            max_tokens=3000,
            temperature=0.1,
            top_p=0.85,
            frequency_penalty=0.2,
            stream=False,
        )
        return completion.choices[0].message.content or ""

    # First step uses task.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as model_pool, concurrent.futures.ThreadPoolExecutor(
        max_workers=1
    ) as image_pool:
        for _ in range(args.max_steps):
            step_index += 1
            is_first = step_index == 1

            user_msg, obs = build_user_message(is_first=is_first, user_task=args.task if is_first else None)
            screenshot = obs["screenshot"]
            current_app = obs["current_app"]

            if getattr(screenshot, "is_sensitive", False):
                emit(
                    {
                        "type": "step",
                        "ts": now_ts(),
                        "index": step_index,
                        "status": "NEEDS_MANUAL",
                        "reason": "sensitive_screen",
                        "current_app": current_app,
                        "screenshot_base64": screenshot.base64_data,
                        "action": {"_metadata": "finish", "message": "[sensitive] 触发敏感屏幕保护，需人工接管。"},
                        "thinking": "",
                        "message": "[sensitive] 触发敏感屏幕保护，需人工接管。",
                    }
                )
                finished = True
                final_message = "[sensitive] 触发敏感屏幕保护，需人工接管。"
                break

            context.append(user_msg)

            started = time.time()
            model_started = time.time()
            model_future = model_pool.submit(call_model, context)

            step_prefix = f"step-{step_index:04d}"
            predicted_image_size_file = f"{step_prefix}.image_size.json"
            predicted_issues_file = f"{step_prefix}.image_issues.json"
            predicted_dump_file = f"{step_prefix}.hidumper.txt"
            predicted_annotated_file = f"{step_prefix}.annotated.png"

            image_size_future: concurrent.futures.Future | None = None
            image_size_started = time.time()

            if image_size_enabled and args.device_type == "hdc" and files_dir:
                from phone_agent.hdc.image_size_misuse import analyze_image_size_misuse_and_write_files

                remote_dump_dir = f"/data/local/tmp/autoglm_hidumper/{run_dir.name if run_dir else 'run'}"

                def _image_job(
                    step_no: int,
                    image_size_file: str,
                    issues_file: str,
                    dump_file: str,
                    annotated_file: str,
                    remote_prefix: str,
                ) -> dict[str, object]:
                    return analyze_image_size_misuse_and_write_files(
                        device_id=device_id,
                        screenshot_base64=screenshot.base64_data,
                        analysis_path=files_dir / image_size_file,
                        issues_path=files_dir / issues_file,
                        dump_path=files_dir / dump_file,
                        marked_screenshot_path=files_dir / annotated_file,
                        excess_mb_threshold=args.image_size_excess_mb,
                        max_issues=args.image_size_max_issues,
                        hidumper_timeout_s=args.image_size_hidumper_timeout_s,
                        seen_issue_keys=seen_issue_keys,
                        remote_dump_dir=remote_dump_dir,
                        remote_name_prefix=remote_prefix,
                    )

                step_no = step_index
                remote_prefix = f"step-{step_no:04d}"
                start_t = image_size_started
                image_size_future = image_pool.submit(
                    _image_job,
                    step_no,
                    predicted_image_size_file,
                    predicted_issues_file,
                    predicted_dump_file,
                    predicted_annotated_file,
                    remote_prefix,
                )

                def _on_image_done(
                    fut: concurrent.futures.Future,
                    *,
                    step_no: int,
                    app_name: str,
                    start_t: float,
                    image_size_file: str,
                    issues_file: str,
                    dump_file: str,
                    annotated_file: str,
                ) -> None:
                    try:
                        res = fut.result()
                    except Exception as e:
                        res = {"ok": False, "error": f"image_size_future:{type(e).__name__}:{e}"}
                    if not isinstance(res, dict):
                        return

                    annotated_name = res.get("marked_screenshot_file")
                    if not isinstance(annotated_name, str) or not annotated_name:
                        annotated_name = None

                    duration_s = round(time.time() - start_t, 3)

                    with image_size_lock:
                        if image_size_summary is not None:
                            try:
                                image_size_summary["steps"].append(
                                    {
                                        "index": step_no,
                                        "issues_count": res.get("issues_count"),
                                        "total_excess_mb": res.get("total_excess_mb"),
                                        "analysis_file": res.get("analysis_file") or image_size_file,
                                        "issues_file": res.get("issues_file") or issues_file,
                                        "dump_file": res.get("dump_file") or dump_file,
                                        "annotated_screenshot_file": annotated_name,
                                        "skipped_duplicate_issues": res.get("skipped_duplicate_issues"),
                                    }
                                )
                                image_size_summary["total_issues"] = int(
                                    image_size_summary.get("total_issues") or 0
                                ) + int(res.get("issues_count") or 0)
                                image_size_summary["total_excess_mb"] = round(
                                    float(image_size_summary.get("total_excess_mb") or 0.0)
                                    + float(res.get("total_excess_mb") or 0.0),
                                    3,
                                )
                                if image_size_summary_path:
                                    image_size_summary_path.write_text(
                                        json.dumps(image_size_summary, ensure_ascii=False, indent=2),
                                        encoding="utf-8",
                                    )
                            except Exception:
                                pass

                        try:
                            if (
                                image_size_all_issues is not None
                                and files_dir
                                and isinstance(res.get("issues_file"), str)
                                and int(res.get("issues_count") or 0) > 0
                            ):
                                issues_path = files_dir / str(res.get("issues_file"))
                                if issues_path.exists():
                                    issues = json.loads(issues_path.read_text(encoding="utf-8"))
                                    if isinstance(issues, list):
                                        for it in issues:
                                            if not isinstance(it, dict):
                                                continue
                                            image_size_all_issues.append(
                                                {
                                                    "step_index": step_no,
                                                    "current_app": app_name,
                                                    "screenshot_file": f"step-{step_no:04d}.png",
                                                    "annotated_screenshot_file": annotated_name,
                                                    **it,
                                                }
                                            )
                                        if image_size_all_issues_path:
                                            image_size_all_issues_path.write_text(
                                                json.dumps(image_size_all_issues, ensure_ascii=False, indent=2),
                                                encoding="utf-8",
                                            )
                        except Exception:
                            pass

                        try:
                            if image_size_seen_path and files_dir:
                                issues_path = files_dir / str(res.get("issues_file") or issues_file)
                                if issues_path.exists():
                                    issues = json.loads(issues_path.read_text(encoding="utf-8"))
                                    if isinstance(issues, list):
                                        for it in issues:
                                            if not isinstance(it, dict):
                                                continue
                                            pixel_map_id = it.get("pixel_map_id")
                                            if isinstance(pixel_map_id, str) and pixel_map_id.strip():
                                                k = pixel_map_id.strip()
                                                if k not in seen_images:
                                                    seen_images[k] = {
                                                        "pixel_map_id": k,
                                                        "first_seen_step": step_no,
                                                    }
                                        image_size_seen_path.write_text(
                                            json.dumps(list(seen_images.values()), ensure_ascii=False, indent=2),
                                            encoding="utf-8",
                                        )
                        except Exception:
                            pass

                    emit(
                        {
                            "type": "image_size",
                            "ts": now_ts(),
                            "index": step_no,
                            "current_app": app_name,
                            "image_size_analysis": res,
                            "image_size_file": image_size_file,
                            "image_issues_file": issues_file,
                            "annotated_screenshot_file": annotated_name,
                            "hidumper_file": dump_file,
                            "image_size_seen_file": "image_size_seen.json" if image_size_seen_path else None,
                            "image_size_duration_s": duration_s,
                        }
                    )

                image_size_future.add_done_callback(
                    lambda fut, _s=step_no, _a=current_app, _t=start_t, _is=predicted_image_size_file, _if=predicted_issues_file, _df=predicted_dump_file, _af=predicted_annotated_file: _on_image_done(
                        fut,
                        step_no=_s,
                        app_name=_a,
                        start_t=_t,
                        image_size_file=_is,
                        issues_file=_if,
                        dump_file=_df,
                        annotated_file=_af,
                    )
                )

            try:
                raw = model_future.result(timeout=model_timeout_s)
            except concurrent.futures.TimeoutError:
                emit(
                    {
                        "type": "step",
                        "ts": now_ts(),
                        "index": step_index,
                        "status": "FAIL",
                        "current_app": current_app,
                        "screenshot_base64": screenshot.base64_data,
                        "action": None,
                        "thinking": "",
                        "message": f"Model error: timeout after {model_timeout_s:.0f}s",
                        "image_size_file": predicted_image_size_file if files_dir else None,
                        "image_issues_file": predicted_issues_file if files_dir else None,
                        "annotated_screenshot_file": None,
                        "hidumper_file": predicted_dump_file if files_dir else None,
                        "image_size_pending": bool(image_size_future),
                        "model_duration_s": round(time.time() - model_started, 3),
                        "duration_s": round(time.time() - started, 3),
                    }
                )
                finished = True
                final_message = f"Model error: timeout after {model_timeout_s:.0f}s"
                break
            except Exception as e:
                emit(
                    {
                        "type": "step",
                        "ts": now_ts(),
                        "index": step_index,
                        "status": "FAIL",
                        "current_app": current_app,
                        "screenshot_base64": screenshot.base64_data,
                        "action": None,
                        "thinking": "",
                        "message": f"Model error: {e}",
                        "image_size_file": predicted_image_size_file if files_dir else None,
                        "image_issues_file": predicted_issues_file if files_dir else None,
                        "annotated_screenshot_file": None,
                        "hidumper_file": predicted_dump_file if files_dir else None,
                        "image_size_pending": bool(image_size_future),
                        "model_duration_s": round(time.time() - model_started, 3),
                        "duration_s": round(time.time() - started, 3),
                    }
                )
                finished = True
                final_message = f"Model error: {e}"
                break

            try:
                thinking, action = parse_action_silent(raw)
            except Exception:
                thinking, action = "", finish_action(message=raw)

            # Mode B: wait for image-size analysis before executing the action
            # (so the dump corresponds to the pre-action UI).
            image_size_result_for_step: dict[str, Any] | None = None
            if image_size_future:
                wait_t0 = time.time()
                try:
                    if not image_size_future.done():
                        emit(
                            {
                                "type": "stderr",
                                "ts": now_ts(),
                                "message": f"[step {step_index}] waiting image_size...",
                            }
                        )
                    deadline = time.time() + max(5.0, float(args.image_size_hidumper_timeout_s) + 15.0)
                    while True:
                        remaining = deadline - time.time()
                        if remaining <= 0:
                            raise concurrent.futures.TimeoutError()
                        try:
                            image_size_future.result(timeout=min(5.0, remaining))
                            break
                        except concurrent.futures.TimeoutError:
                            waited = time.time() - wait_t0
                            emit(
                                {
                                    "type": "stderr",
                                    "ts": now_ts(),
                                    "message": f"[step {step_index}] waiting image_size... {waited:.0f}s",
                                }
                            )
                except Exception as e:
                    emit(
                        {
                            "type": "stderr",
                            "ts": now_ts(),
                            "message": f"[step {step_index}] image_size wait error: {type(e).__name__}: {e}",
                        }
                    )
                emit(
                    {
                        "type": "stderr",
                        "ts": now_ts(),
                        "message": f"[step {step_index}] image_size wait done in {time.time() - wait_t0:.3f}s",
                    }
                )
                try:
                    v = image_size_future.result(timeout=0)
                    if isinstance(v, dict):
                        image_size_result_for_step = v
                except Exception:
                    pass

            annotated_name_for_step: str | None = None
            if isinstance(image_size_result_for_step, dict):
                v = image_size_result_for_step.get("marked_screenshot_file")
                if isinstance(v, str) and v:
                    annotated_name_for_step = v

            if action.get("_metadata") == "do" and action.get("action") in ("Take_over", "Interact"):
                msg = action.get("message") or "User intervention required"
                emit(
                    {
                        "type": "step",
                        "ts": now_ts(),
                        "index": step_index,
                        "status": "NEEDS_MANUAL",
                        "current_app": current_app,
                        "screenshot_base64": screenshot.base64_data,
                        "image_size_file": predicted_image_size_file if files_dir else None,
                        "image_issues_file": predicted_issues_file if files_dir else None,
                        "annotated_screenshot_file": annotated_name_for_step,
                        "hidumper_file": predicted_dump_file if files_dir else None,
                        "image_size_pending": bool(image_size_future and not image_size_future.done()),
                        "action": action,
                        "thinking": thinking,
                        "raw": raw,
                        "message": msg,
                        "finished": True,
                        "model_duration_s": round(time.time() - model_started, 3),
                        "duration_s": round(time.time() - started, 3),
                    }
                )
                finished = True
                final_message = msg
                break

            context[-1] = MessageBuilder.remove_images_from_message(context[-1])

            result = action_handler.execute(action, screenshot.width, screenshot.height)

            context.append(
                MessageBuilder.create_assistant_message(
                    f"<think></think><answer>{raw}</answer>"
                )
            )

            finished = action.get("_metadata") == "finish" or result.should_finish
            msg = result.message or action.get("message") or ""

            emit(
                {
                    "type": "step",
                    "ts": now_ts(),
                    "index": step_index,
                    "status": "PASS" if result.success else "FAIL",
                    "current_app": current_app,
                    "screenshot_base64": screenshot.base64_data,
                    "image_size_file": predicted_image_size_file if files_dir else None,
                    "image_issues_file": predicted_issues_file if files_dir else None,
                    "annotated_screenshot_file": annotated_name_for_step,
                    "hidumper_file": predicted_dump_file if files_dir else None,
                    "image_size_pending": bool(image_size_future and not image_size_future.done()),
                    "action": action,
                    "thinking": thinking,
                    "raw": raw,
                    "message": msg,
                    "finished": finished,
                    "model_duration_s": round(time.time() - model_started, 3),
                    "duration_s": round(time.time() - started, 3),
                }
            )

            if finished:
                final_message = msg or "Task completed"
                break
            if args.delay_s and args.delay_s > 0:
                time.sleep(args.delay_s)

    if not finished:
        final_message = "Max steps reached"

    emit(
        {
            "type": "done",
            "ts": now_ts(),
            "status": "PASS" if finished and not final_message.startswith("Model error:") else "FAIL",
            "message": final_message,
            "steps": step_index,
            "meta": meta,
        }
    )
    return 0 if finished else 1


if __name__ == "__main__":
    raise SystemExit(main())
