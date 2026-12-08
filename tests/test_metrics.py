import unittest

from holemiss_bench.metrics import aggregate_cell, window_metrics
from holemiss_bench.models import RequestRecord, WindowRecord


def rec(rid, role, t0, gen=2, ttft_ms=100.0, step_ms=100.0, error=None):
    chunks = []
    t = t0 + int(ttft_ms * 1e6)
    for _ in range(gen):
        chunks.append((t, 1))
        t += int(step_ms * 1e6)
    return RequestRecord(
        rid=rid, role=role, family=0, n_prompt=100, gen=gen, t_send_ns=t0,
        chunks=chunks, token_ids=[1] * gen, error=error, finish=None if error else "length",
    )


def window(requests, start=0, end=1_000_000_000, arm="HR"):
    return WindowRecord(
        cell_id="main/test/moderate/HR/mid", kind="main", profile="qwen32b-16k",
        load="moderate", arm=arm, policy="repair", hole="mid", window=1, warmup=False,
        trace_lock="x" * 64, scheduled_requests=len(requests), arrival_span_s=55.0,
        started_ns=start, ended_ns=end, fault_status="none", requests=requests,
    )


class MetricsTest(unittest.TestCase):
    def test_window_cohorts_and_slo(self):
        reqs = [
            rec("X", "X", 0),
            rec("H", "H", 0),
            rec("D", "D", 0),
            rec("P", "P", 0, error=None),
        ]
        # 3 healthy + 1 X; all pass at 3000 ms TTFT / 130 ms TPOT? TPOT is 100 ms, pass.
        out = window_metrics(window(reqs), 3000.0, 130.0)
        self.assertEqual(out["all_n"], 4)
        self.assertEqual(out["all_pass"], 4)
        self.assertEqual(out["healthy_n"], 3)
        self.assertEqual(out["x_n"], 1)
        self.assertEqual(out["x_pass"], 1)

    def test_tpot_limit(self):
        reqs = [rec("X", "X", 0, gen=3, ttft_ms=10, step_ms=200)]
        out = window_metrics(window(reqs), 3000.0, 130.0)
        self.assertEqual(out["all_pass"], 0)  # TPOT = 200 ms > 130

    def test_aggregate_goodput(self):
        reqs = [rec("X", "X", 0), rec("H", "H", 0)]
        w1 = window_metrics(window(reqs, end=1_000_000_000), 3000.0, 130.0)
        w1["arrival_span_s"] = 55.0
        agg = aggregate_cell([w1], 55.0)
        self.assertAlmostEqual(agg["goodput_a_rps"], 2 / 55.0)
        self.assertAlmostEqual(agg["goodput_b_rps"], 2 / 1.0)


if __name__ == "__main__":
    unittest.main()
