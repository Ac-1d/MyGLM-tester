import json
import tempfile
import unittest
from pathlib import Path

from scripts.hapray_performance_analysis import analyze_report


class HaprayPerformanceAnalysisTests(unittest.TestCase):
    def test_analyze_report_writes_detector_result_to_requested_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report_dir = root / "report"
            output_path = root / "analysis.json"
            report_dir.mkdir()

            result = analyze_report(report_dir, output_path)

            self.assertEqual(result["diagnosis"]["status"], "healthy")
            self.assertEqual(result["diagnosis"]["summary"], "未检出已知性能问题")
            self.assertEqual(result["matches_count"], 0)
            self.assertGreaterEqual(result["rules_count"], 1)
            self.assertEqual(result["features"]["report_root"], str(report_dir))
            self.assertEqual(json.loads(output_path.read_text(encoding="utf-8")), result)


if __name__ == "__main__":
    unittest.main()
