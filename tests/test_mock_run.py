import asyncio
import contextlib
import io
import json
import os
import tempfile
import unittest

from holemiss_bench.cli import main
from holemiss_bench.config import load_config
from holemiss_bench.analysis import analyze_run
from holemiss_bench.runner import plan_cells, run_cells

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class MockRunTest(unittest.TestCase):
    def test_one_cell_pipeline(self):
        cfg = load_config(os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml"))
        cfg["window"]["warmup_windows"] = 1
        cfg["window"]["measured_windows"] = 1
        cfg["backend"]["mock"] = {"time_scale": 0.001}
        cells = [c for c in plan_cells(cfg) if c.arm == "H1"][:1]
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(run_cells(cfg, cells, tmp, backend_kind="mock", no_analyze=True))
            self.assertTrue(os.path.exists(os.path.join(tmp, "raw", "windows.jsonl")))
            summary = analyze_run(tmp, cfg)
            self.assertEqual(summary["counts"]["windows"], 1)
            self.assertEqual(summary["counts"]["cells"], 1)
            with open(os.path.join(tmp, "summary.json")) as fh:
                self.assertEqual(json.load(fh)["counts"]["cells"], 1)

    def test_cli_plan(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["plan", "--config", os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml"), "--limit", "1"]), 0)


if __name__ == "__main__":
    unittest.main()