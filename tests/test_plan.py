import json
import os
import subprocess
import sys
import unittest

from holemiss_bench.config import load_config
from holemiss_bench.runner import plan_cells, plan_summary

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PlanTest(unittest.TestCase):
    def test_exp1_matrix(self):
        cfg = load_config(os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml"))
        cells = plan_cells(cfg)
        summary = plan_summary(cfg, cells)
        self.assertEqual(len(cells), 88)
        self.assertEqual(summary["measured_windows"], 440)
        self.assertEqual(summary["cells_by_kind"]["main"], 48)
        self.assertEqual(summary["cells_by_kind"]["position"], 16)
        self.assertEqual(summary["cells_by_kind"]["size"], 12)
        self.assertEqual(summary["cells_by_kind"]["multiregion"], 12)
        self.assertNotIn("H0", {c.arm for c in cells})

    def test_cli_exp1_slice_matches_dry_run(self):
        config = os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml")
        selection = [
            "exp1", "--config", config, "--matrix", "main",
            "--profile", "qwen32b-128k", "--load", "high", "--arm", "R", "--arm", "HR",
        ]
        cli = [sys.executable, "-m", "holemiss_bench"]
        plan = json.loads(subprocess.check_output([*cli, "plan", *selection, "--json"], cwd=ROOT))
        run = json.loads(subprocess.check_output([*cli, "run", *selection, "--dry-run"], cwd=ROOT))
        self.assertEqual(plan["cells"], run["cells"])
        self.assertEqual(plan["summary"]["profiles"], ["qwen32b-128k"])
        self.assertEqual(plan["summary"]["loads"], ["high"])
        self.assertEqual(plan["summary"]["arms"], ["HR", "R"])
        self.assertEqual(plan["summary"]["cells"], 2)
        self.assertEqual(plan["summary"]["measured_windows"], 10)

    def test_cli_rejects_empty_slice(self):
        config = os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml")
        result = subprocess.run(
            [sys.executable, "-m", "holemiss_bench", "plan", "exp1",
             "--config", config, "--matrix", "main", "--arm", "H0"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no cells selected", result.stderr)

    def test_exp3_matrix(self):
        cfg = load_config(os.path.join(ROOT, "experiments", "exp3-break-even", "config.yaml"))
        cells = plan_cells(cfg)
        self.assertEqual(len(cells), 42)
        self.assertEqual(len(cells) * cfg["window"]["measured_windows"], 210)


if __name__ == "__main__":
    unittest.main()
