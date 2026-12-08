import os
import unittest

from holemiss_bench.config import load_config
from holemiss_bench.runner import make_cell
from holemiss_bench.schedule import make_schedule

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(os.path.join(ROOT, "experiments", "exp1-slo-campaign", "config.yaml"))

    def test_window_shape_and_anchor_timing(self):
        cell = make_cell(self.cfg, "main", "qwen32b-16k", "high", "HR", "mid")
        events, lock, prefix = make_schedule(self.cfg, cell, 1)
        self.assertEqual(len(prefix), 15232)
        roles = [e.role for e in events]
        self.assertEqual(roles.count("X"), 1)
        self.assertEqual(roles.count("P"), 1)
        self.assertEqual(roles.count("D"), 2)
        x = next(e for e in events if e.role == "X")
        self.assertAlmostEqual(x.at_s, 40.0)
        d_times = [e.at_s for e in events if e.role == "D"]
        self.assertAlmostEqual(min(d_times), 30.0)
        self.assertAlmostEqual(max(d_times), 30.0)
        p = next(e for e in events if e.role == "P")
        self.assertAlmostEqual(p.at_s, 40.0)
        self.assertEqual(x.fault_blocks, (59,))
        self.assertEqual(len(lock), 64)

    def test_trace_lock_is_arm_independent(self):
        h1 = make_cell(self.cfg, "main", "qwen32b-128k", "moderate", "H1", "mid")
        hr = make_cell(self.cfg, "main", "qwen32b-128k", "moderate", "HR", "mid")
        a_events, a_lock, a_prefix = make_schedule(self.cfg, h1, 2)
        b_events, b_lock, b_prefix = make_schedule(self.cfg, hr, 2)
        self.assertEqual(a_lock, b_lock)
        self.assertEqual(a_prefix, b_prefix)
        self.assertEqual([(e.rid, e.role, e.at_s) for e in a_events],
                         [(e.rid, e.role, e.at_s) for e in b_events])

    def test_tail_distance(self):
        cfg = load_config(os.path.join(ROOT, "experiments", "exp3-break-even", "config.yaml"))
        cell = make_cell(cfg, "break_even", "qwen32b-32k", "moderate", "HR", "tail128")
        # 31616 - 128 = 31488 -> block 246 of 128 tokens
        self.assertEqual(cell.blocks, (246,))


if __name__ == "__main__":
    unittest.main()
