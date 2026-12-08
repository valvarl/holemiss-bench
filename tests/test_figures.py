import importlib.util
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "data", "frozen-exp1")
HAVE_PLOT = all(importlib.util.find_spec(m) is not None for m in ("matplotlib", "pandas", "numpy"))


@unittest.skipUnless(HAVE_PLOT, "matplotlib/pandas/numpy not installed; install .[plot]")
class FigureTest(unittest.TestCase):
    def test_frozen_figures_and_values(self):
        from holemiss_bench.figures import generate

        with tempfile.TemporaryDirectory() as tmp:
            manifest = generate(FIX, tmp)
            for name in ("ascend-exp1-ttft.png", "ascend-exp1-slo-goodput.png",
                         "ascend-exp1-position.png", "ascend-exp1-sensitivity.png",
                         "ascend-exp1-itl.png", "ascend-exp1-decode-timing.png"):
                self.assertTrue(os.path.getsize(os.path.join(tmp, name)) > 0, name)
            self.assertEqual(manifest["computed"]["cells"], 88)
            self.assertEqual(manifest["computed"]["windows"], 440)
            high = manifest["computed"]["128k_high"]
            self.assertAlmostEqual(high["R"]["x_ttft_ms_p50"], 19195.550028, places=5)
            self.assertAlmostEqual(high["HR"]["x_ttft_ms_p50"], 2554.361780, places=5)
            self.assertAlmostEqual(high["R"]["slo"], 31 / 84, places=12)
            self.assertAlmostEqual(high["HR"]["slo"], 73 / 84, places=12)

    def test_faulted_only_slice_generates_all_figures(self):
        from holemiss_bench.cli import main

        config = os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "run")
            figures = os.path.join(tmp, "figures")
            self.assertEqual(main([
                "run", "exp1", "--config", config, "--matrix", "main",
                "--profile", "qwen32b-128k", "--load", "high", "--arm", "R", "--arm", "HR",
                "--backend", "mock", "--time-scale", "0.001", "--out", run,
            ]), 0)
            self.assertEqual(main(["figures", "--input", run, "--out", figures]), 0)
            with open(os.path.join(figures, "figures.json"), encoding="utf-8") as fh:
                manifest = json.load(fh)
            self.assertEqual(manifest["computed"]["windows"], 10)
            self.assertEqual(set(manifest["computed"]["128k_high"]), {"R", "HR"})
            self.assertEqual(len([name for name in os.listdir(figures) if name.endswith(".png")]), 6)


if __name__ == "__main__":
    unittest.main()
