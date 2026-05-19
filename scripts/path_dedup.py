"""Test path deduplication using LLM screenshot comparison.

Compares consecutive step screenshots to detect redundant steps where
the page state returns to a previous state. Steps between identical
states are removed to produce an optimized test path.

Usage:
  python scripts/path_dedup.py --run-dir docs/deploy/web_runs/<id> \
    --base-url https://aihubmix.com/v1 --model gpt-4o --api-key <key>
"""

import argparse
import base64
import json
import re
import sys
import time
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from scripts.events_to_hypium import load_events

DEDUP_PROMPT = """\
You are comparing two screenshots from a mobile app test execution.

Screenshot A is from step {step_a}, where the action was: {action_a}
Screenshot B is from step {step_b}, where the action was: {action_b}

Determine if these two screenshots show the SAME page state. "Same" means:
1. Same app and same page/screen (UI layout and visible elements are essentially identical)
2. Different page, different dialog, or significantly different content means DIFFERENT

Respond with ONLY one word: "same" or "different"
"""

ADJACENT_PROMPT = """\
You are comparing two ADJACENT steps from a mobile app test execution.

Step A (step {step_a}): action={action_a}
Step A model thinking: {thinking_a}

Step B (step {step_b}): action={action_b}
Screenshot A is the state before step A's action, screenshot B is the state after step A's action.

These two steps are adjacent, meaning step B is the immediate result of step A. Determine if step A actually changed the page state:
1. If step A performed a meaningful operation (tapped something, typed text, navigated, swiped to new content) and the page genuinely changed → DIFFERENT
2. If step A's action had no visible effect (page looks identical before and after) → same

Respond with ONLY one word: "same" or "different"
"""


def emit(obj: dict) -> None:
    try:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except BrokenPipeError:
        raise SystemExit(0)


def _ts() -> str:
    return time.strftime("%H:%M:%S")

def emit_progress(msg: str) -> None:
    try:
        sys.stderr.write(json.dumps({"type": "progress", "message": msg, "ts": _ts()}) + "\n")
        sys.stderr.flush()
    except Exception:
        pass


def load_screenshot_b64(files_dir: Path, step_index: int) -> str | None:
    filename = f"step-{step_index:04d}.png"
    filepath = files_dir / filename
    if not filepath.exists():
        return None
    return base64.b64encode(filepath.read_bytes()).decode("utf-8")


def compare_screenshots(client, model: str, b64_a: str, b64_b: str,
                        step_a: int, step_b: int, action_a: str, action_b: str,
                        is_adjacent: bool = False, thinking_a: str = "") -> tuple[bool, str]:
    """Ask LLM if two screenshots show the same page state. Returns (is_same, error_msg)."""
    if is_adjacent:
        prompt = ADJACENT_PROMPT.format(
            step_a=step_a, step_b=step_b, action_a=action_a, action_b=action_b,
            thinking_a=thinking_a if thinking_a else "(none)",
        )
    else:
        prompt = DEDUP_PROMPT.format(
            step_a=step_a, step_b=step_b, action_a=action_a, action_b=action_b,
        )
        # emit_progress(prompt)

    content = [
        {"type": "text", "text": prompt},
        {
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{b64_a}"},
        },
        {
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{b64_b}"},
        },
    ]

    try:
        completion = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": content}],
            # max_tokens=10,
            temperature=0,
        )
        response = (completion.choices[0].message.content or "").strip().lower()
        is_same = "same" in response and "different" not in response
        return is_same, ""
    except Exception as e:
        return False, f"LLM API error (step {step_a} vs {step_b}): {e}"


def _extract_steps_with_events(events: list[dict]) -> list[dict]:
    """Extract step events with action data and thinking/message."""
    steps = []
    for event in events:
        if event.get("type") != "step":
            continue
        action = event.get("action")
        if not action:
            continue
        metadata = action.get("_metadata")
        if not metadata or metadata not in ("do", "finish"):
            continue
        if metadata == "finish":
            continue
        action_name = action.get("action")
        if not action_name:
            continue
        steps.append({
            "index": event.get("index", 0),
            "action": action_name,
            "params": action,
            "status": event.get("status", ""),
            "thinking": event.get("thinking", ""),
            "message": event.get("message", ""),
        })
    return steps


def _build_step_description(step: dict) -> str:
    """Build a human-readable description for a step."""
    action = step["action"]
    params = step.get("params", {})
    desc = f"step {step['index']}: {action}"
    if action == "Tap":
        desc += f" at ({params.get('element', [0, 0])[0]}, {params.get('element', [0, 0])[1]})"
    elif action == "Swipe":
        desc += f" from {params.get('start')} to {params.get('end')}"
    elif action == "Type":
        text = params.get("text", "")
        desc += f' "{text[:30]}"'
    elif action == "Launch":
        desc += f" {params.get('app', '')}"
    if step.get("message"):
        msg = step["message"]
        if len(msg) > 60:
            msg = msg[:60] + "..."
        desc += f" [{msg}]"
    if step.get("thinking"):
        thinking = step["thinking"].replace('\n', '\\n')
        if len(thinking) > 100:
            thinking = thinking[:100] + "..."
        desc += f"<thinking>{thinking}<thinking>"
    return desc


VERIFICATION_PROMPT = """\
You are verifying whether intermediate steps in a test path are redundant.

Test task: {task}

We detected that step {step_a} and step {step_c} have the same page state.
{desc_a}
{desc_c}

Intermediate steps between them (candidates for removal):
{intermediate_steps}

Judging criteria:
- REMOVE if: the intermediate steps are trial-and-error attempts (tapped wrong element, swiped in wrong direction), repeated actions on the same spot, exploratory scrolling that returned to the starting point, or actions that had no lasting effect.
- REMOVE if: the intermediate steps do not contribute to completing the test task. For example, if the task is "search for X" but the intermediate steps are browsing unrelated content.
- KEEP if: the intermediate steps performed a distinct operation relevant to the test task, even though the page returned to the same visual state (e.g. submitted a form, triggered a popup and dismissed it, completed a transaction).

Respond with ONLY a JSON object: {{"should_remove": true/false, "reason": "brief explanation"}}
"""


def verify_removal(client, model: str, task: str,
                   step_a: dict, step_c: dict,
                   intermediate_steps: list[dict]) -> tuple[bool, str]:
    """Ask LLM whether intermediate steps between two matching states can be removed.
    Returns (should_remove, reason)."""
    desc_a = _build_step_description(step_a)
    desc_c = _build_step_description(step_c)

    inter_lines = []
    for s in intermediate_steps:
        inter_lines.append(_build_step_description(s))
    intermediate_str = "\n".join(inter_lines) if inter_lines else "(none)"

    prompt = VERIFICATION_PROMPT.format(
        task=task,
        step_a=step_a["index"],
        step_c=step_c["index"],
        desc_a=desc_a,
        desc_c=desc_c,
        intermediate_steps=intermediate_str,
    )
    # emit_progress(prompt)

    try:
        completion = client.chat.completions.create(
            # model=model,
            model = "gemini-2.5-flash",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        response = (completion.choices[0].message.content or "").strip()
        # Strip markdown code block markers if present
        response = re.sub(r"^```(?:json)?\s*\n?", "", response)
        response = re.sub(r"\n?```\s*$", "", response)
        response = response.strip()
        # Extract JSON from response
        try:
            result = json.loads(response)
            should_remove = bool(result.get("should_remove", False))
            reason = str(result.get("reason", ""))
        except (json.JSONDecodeError, AttributeError):
            # Fallback: try to extract JSON object from response
            m = re.search(r'\{[^}]+\}', response)
            if m:
                try:
                    result = json.loads(m.group())
                    should_remove = bool(result.get("should_remove", False))
                    reason = str(result.get("reason", ""))
                except (json.JSONDecodeError, AttributeError):
                    should_remove = "remove" in response.lower() and "keep" not in response.lower()
                    reason = response
            else:
                should_remove = "remove" in response.lower() and "keep" not in response.lower()
                reason = response
        return should_remove, reason
    except Exception as e:
        return False, f"LLM API error during verification: {e}"


def deduplicate(
    run_dir: Path,
    client,
    model: str,
    steps: list[dict],
    task: str = "",
) -> dict:
    files_dir = run_dir / "files"
    if not files_dir.exists():
        return {
            "success": False,
            "error": f"No files/ directory found in {run_dir}",
        }

    n = len(steps)
    if n <= 1:
        return {
            "success": True,
            "original_steps": [s["index"] for s in steps],
            "optimized_steps": [s["index"] for s in steps],
            "removed_steps": [],
            "comparison_log": [],
            "removed_count": 0,
            "original_count": n,
            "optimized_count": n,
        }

    # Preload all screenshots
    screenshots: dict[int, str] = {}
    for s in steps:
        b64 = load_screenshot_b64(files_dir, s["index"])
        if b64:
            screenshots[s["index"]] = b64

    # Build action descriptions for each step
    action_desc: dict[int, str] = {
        s["index"]: f"{s['action']}" for s in steps
    }

    # Track which steps are kept (all start as kept)
    removed = set()
    comparison_log = []

    # Scan from last step backward
    # For each step i (from end), compare with each earlier step j
    # If match found: remove steps j..i (inclusive of j, exclusive of i is wrong per plan)
    # Actually per plan: remove A through C (inclusive), keep C
    # So if j matches i, remove j..i-1, keep i
    emit_progress(f"[{_ts()}] 开始分析 {n} 个步骤...")
    start_time = time.time()

    # Work from the end. For each step position (going backward),
    # try to find a matching earlier step.
    i = n - 1  # index into steps list
    while i > 0:
        step_i = steps[i]
        b64_i = screenshots.get(step_i["index"])
        if not b64_i:
            i -= 1
            continue

        found_match = False
        j = i - 1
        while j >= 0:
            step_j = steps[j]
            b64_j = screenshots.get(step_j["index"])

            if not b64_j or step_j["index"] in removed:
                j -= 1
                continue

            emit_progress(
                f"对比 step {step_j['index']} ({action_desc[step_j['index']]}) vs "
                f"step {step_i['index']} ({action_desc[step_i['index']]})..."
            )

            # Use separate prompt for adjacent steps
            is_adj = (i == j + 1)
            thinking_a = steps[j].get("thinking", "")

            t0 = time.time()
            is_same, err_msg = compare_screenshots(
                client, model,
                b64_j, b64_i,
                step_j["index"], step_i["index"],
                action_desc[step_j["index"]], action_desc[step_i["index"]],
                is_adjacent=is_adj,
                thinking_a=thinking_a,
            )
            elapsed = time.time() - t0

            if err_msg:
                emit_progress(err_msg)
                is_same = False  # On error, treat as different (safer)

            comparison_log.append({
                "step_a": step_j["index"],
                "step_b": step_i["index"],
                "same": is_same,
                "ts":_ts(),
                "elapsed":f"{elapsed:.1f}s"
            })

            if is_same:
                intermediate = [steps[k] for k in range(j, i)]
                verified = True
                verify_reason = ""
                emit_progress(f"[{_ts()}] step {step_j['index']} 与 step {step_i['index']} 页面相同，")

                # 如果不是相邻状态，添加一层验证环节
                if task and intermediate and not is_adj:
                    emit_progress(
                        f"验证中间步骤是否冗余..."
                    )
                    t1 = time.time()
                    verified, verify_reason = verify_removal(
                        client, model, task, steps[j], steps[i], intermediate,
                    )
                    verify_elapsed = time.time() - t1
                    emit_progress(
                        f"[{_ts()}] 验证结果：{'可删除' if verified else '保留'} "
                        f" reason: {verify_reason}"
                        f"({verify_elapsed:.1f}s)"
                    )

                if verified:
                    for k in range(j, i):
                        removed.add(steps[k]["index"])
                    emit_progress(
                        f"[{_ts()}] 去除步骤 {step_j['index']}~{steps[i-1]['index']}"
                    )
                comparison_log[-1]["verified"] = verified
                comparison_log[-1]["verify_reason"] = verify_reason
                found_match = verified
                break
            else:
                emit_progress(
                    f"[{_ts()}] step {step_j['index']} 与 step {step_i['index']} 不同 ({elapsed:.1f}s)"
                )

            j -= 1

        if not found_match:
            # No match found, this step is kept, move to previous
            i -= 1
        else:
            # Found a match at j, continue scanning from j-1
            i = j

    original_indices = [s["index"] for s in steps]
    optimized_indices = [s["index"] for s in steps if s["index"] not in removed]
    removed_indices = [s["index"] for s in steps if s["index"] in removed]

    total_elapsed = time.time() - start_time
    emit_progress(f"[{_ts()}] 分析完成，总耗时 {total_elapsed:.1f}s")

    return {
        "success": True,
        "original_steps": original_indices,
        "optimized_steps": optimized_indices,
        "removed_steps": removed_indices,
        "comparison_log": comparison_log,
        "removed_count": len(removed_indices),
        "original_count": n,
        "optimized_count": len(optimized_indices),
        "elapsed_s": round(total_elapsed, 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Deduplicate test execution path using LLM")
    parser.add_argument("--run-dir", required=True, help="Run directory containing events.ndjson")
    parser.add_argument("--base-url", default="https://aihubmix.com/v1", help="LLM API base URL")
    parser.add_argument("--model", default="glm-4.6v", help="Model name")
    parser.add_argument("--api-key", default="", help="LLM API key")

    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    if not run_dir.exists():
        emit({"success": False, "error": f"Run directory not found: {run_dir}"})
        sys.exit(1)

    events = load_events(run_dir)
    steps = _extract_steps_with_events(events)

    if not steps:
        emit({"success": False, "error": "No action steps found in events"})
        sys.exit(1)

    emit_progress(f"加载了 {len(steps)} 个步骤")
    emit_progress(f"model:{args.model}")

    # Load task description from meta.json
    task = ""
    meta_path = run_dir / "meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            task = meta.get("task", "")
            if task:
                emit_progress(f"任务描述: {task[:80]}...")
        except Exception:
            pass

    from openai import OpenAI

    client = OpenAI(base_url=args.base_url, api_key=args.api_key, timeout=120.0)

    result = deduplicate(run_dir, client, args.model, steps, task=task)

    # Save result to run directory
    result_path = run_dir / "dedup_result.json"
    try:
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

    emit(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
