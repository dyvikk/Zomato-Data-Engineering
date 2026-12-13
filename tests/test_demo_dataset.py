"""Regression checks for the checked-in synthetic demo data."""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "demo" / "source"
CLEANER = ROOT / "scripts" / "clean_zomato_data.py"
EXPECTED_ROWS = {
    "food.csv": 2,
    "restaurant.csv": 2,
    "menu.csv": 3,
    "users.csv": 2,
    "reviews.csv": 3,
    "orders.csv": 4,
    "order_items.csv": 4,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DemoDatasetTests(unittest.TestCase):
    def test_sample_cleans_with_expected_counts_and_preserves_inputs(self) -> None:
        before = {path.name: sha256(path) for path in SAMPLE.glob("*.csv")}
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "processed"
            result = subprocess.run(
                [sys.executable, str(CLEANER), "--input-dir", str(SAMPLE), "--output-dir", str(output)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            report = json.loads((output / "data_quality_report.json").read_text(encoding="utf-8"))
            self.assertFalse(report["source_files_modified"])
            self.assertTrue(report["menu_rows_preserved_for_audit"])
            for filename, expected_count in EXPECTED_ROWS.items():
                with (output / filename).open(encoding="utf-8", newline="") as stream:
                    self.assertEqual(len(list(csv.reader(stream))) - 1, expected_count, filename)
                self.assertEqual(report["files"][filename]["rows"], expected_count)

            self.assertEqual(report["files"]["menu.csv"]["menu_rows_missing_restaurant"], 1)
            self.assertIn("All source menu rows were kept", result.stdout)

        after = {path.name: sha256(path) for path in SAMPLE.glob("*.csv")}
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
