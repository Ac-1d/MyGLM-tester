from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts.hapray_replay import (
    HaprayCommand,
    build_hapray_command,
    copy_scripts_to_hapray,
    find_venv_python,
    persist_replay_report,
    start_hapray_process,
    wsl_unc_to_linux_path,
)


class HaprayReplayWslTests(unittest.TestCase):
    def test_wsl_unc_to_linux_path_converts_wsl_localhost_path(self):
        parsed = wsl_unc_to_linux_path(
            r"\\wsl.localhost\Ubuntu\home\acid\projects\ArkAnalyzer-HapRay\perf_testing"
        )

        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.distro, "Ubuntu")
        self.assertEqual(parsed.linux_path, "/home/acid/projects/ArkAnalyzer-HapRay/perf_testing")

    def test_build_hapray_command_runs_wsl_python_for_wsl_unc_path(self):
        hapray_root = r"\\wsl.localhost\Ubuntu\home\acid\projects\ArkAnalyzer-HapRay\perf_testing"
        venv_python = Path(hapray_root) / ".venv" / "bin" / "python"

        spec = build_hapray_command(
            hapray_root=Path(hapray_root),
            venv_python=venv_python,
            testcase="PerfLoad_demo",
            memory=True,
        )

        self.assertIsNone(spec.cwd)
        self.assertEqual(
            spec.python_display,
            "/home/acid/projects/ArkAnalyzer-HapRay/perf_testing/.venv/bin/python",
        )
        self.assertEqual(
            spec.cmd,
            [
                "wsl.exe",
                "-d",
                "Ubuntu",
                "--cd",
                "/home/acid/projects/ArkAnalyzer-HapRay/perf_testing",
                "--",
                "bash",
                "-ic",
                "exec /home/acid/projects/ArkAnalyzer-HapRay/perf_testing/.venv/bin/python -m scripts.main perf --run_testcases PerfLoad_demo --round 1 --memory",
            ],
        )

    def test_find_venv_python_accepts_wsl_symlink_visible_to_lexists(self):
        hapray_root = Path(
            r"\\wsl.localhost\Ubuntu\home\acid\projects\ArkAnalyzer-HapRay\perf_testing"
        )

        def fake_exists(_candidate):
            return False

        def fake_lexists(candidate):
            return str(candidate).replace("/", "\\").endswith(r"\.venv\bin\python")

        with patch("scripts.hapray_replay.Path.exists", fake_exists), patch(
            "scripts.hapray_replay.os.path.lexists", fake_lexists
        ):
            self.assertEqual(find_venv_python(hapray_root), hapray_root / ".venv" / "bin" / "python")

    def test_start_hapray_process_uses_utf8_replacement_decoding(self):
        command = HaprayCommand(
            cmd=["python", "--version"],
            cwd=None,
            python_display="python",
            hapray_dir_display="/tmp/hapray",
        )

        with patch("scripts.hapray_replay.subprocess.Popen") as popen:
            start_hapray_process(command)

        self.assertEqual(popen.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(popen.call_args.kwargs["errors"], "replace")

    def test_copy_scripts_to_hapray_patches_json_device_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_dir = root / "run"
            hapray_root = root / "perf_testing"
            run_dir.mkdir()
            (run_dir / "PerfLoad_demo.py").write_text("# demo\n", encoding="utf-8")
            (run_dir / "PerfLoad_demo.json").write_text(
                json.dumps({
                    "environment": [{"type": "device", "label": "phone"}],
                    "driver": {"py_file": ["PerfLoad_demo.py"]},
                }),
                encoding="utf-8",
            )

            copy_scripts_to_hapray(run_dir, hapray_root, "PerfLoad_demo", device_label="2in1")

            copied_json = hapray_root / "hapray" / "testcases" / "autoglm" / "PerfLoad_demo.json"
            config = json.loads(copied_json.read_text(encoding="utf-8"))
            self.assertEqual(config["environment"][0]["label"], "2in1")

    def test_persist_replay_report_writes_latest_report_to_run_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            report = {
                "report_path": r"D:\hapray\reports\20260518\PerfLoad_demo",
                "steps": [{"name": "step1"}],
            }

            persist_replay_report(run_dir, report)

            saved = json.loads((run_dir / "hapray_replay_report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, report)


if __name__ == "__main__":
    unittest.main()
