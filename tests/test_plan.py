import os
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

    def test_exp3_matrix(self):
        cfg = load_config(os.path.join(ROOT, "experiments", "exp3-break-even", "config.yaml"))
        cells = plan_cells(cfg)
        self.assertEqual(len(cells), 42)
        self.assertEqual(len(cells) * cfg["window"]["measured_windows"], 210)


if __name__ == "__main__":
    unittest.main()
