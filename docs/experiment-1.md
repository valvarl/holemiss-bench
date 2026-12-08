# Experiment 1 — serving impact of a failed external KV read

## Question

When one request loses part of its external KV cache, how much extra time does it spend
waiting for its first token, and what happens to other requests sharing the same engine?
Compare `repair` (selective restore) with `recompute` on the same frozen trace.

## Design

- One engine = one cell; one warm-up window + five measured windows.
- Main matrix: 4 contexts × 3 loads × 4 arms = 48 cells (240 windows).
- Sensitivity: position (16 cells), contiguous size (12), disjoint regions (12) = 40 cells
  (200 windows). Total **88 cells / 440 measured windows**.
- Arms:
  - **H1** healthy, recompute selected, no fault;
  - **H2** healthy, repair selected, no fault;
  - **R** failed GET, recompute;
  - **HR** same failed GET, repair.
- H0 (upstream external-KV baseline) is declared BLOCKED and excluded; it is never
  replaced by the candidate stack.
- Window: fixed 55 s arrival span; X at 40 s; fixture armed at 39 s (1 s before X);
  two D anchors (256 tokens) 10 s before X; one uncached P anchor (2048 tokens) at X.
- Fault: one 128-token logical block for main; position/size/region sweeps vary geometry.
- Frozen SLO: see [metrics.md](metrics.md).

## Commands

```bash
# CPU-only smoke of the full pipeline (not evidence)
holemiss-bench plan exp1 --config experiments/exp1-slo-campaign/config.yaml
holemiss-bench run exp1 --config experiments/exp1-slo-campaign/config.yaml \
  --backend mock --matrix main --quick --out runs/exp1-smoke
holemiss-bench analyze runs/exp1-smoke

# Real NPU run on the pinned stack (requires model + runtime)
export HOLEMISS_MODEL=/path/to/Qwen3-32B
export HOLEMISS_FAULT_DIR=/tmp/holemiss-faults
holemiss-bench run exp1 --config experiments/exp1-slo-campaign/config.yaml \
  --backend asyncllm --matrix main --out runs/exp1-main
```

## Outputs

- `plan.json` — resolved cells, hashes, backend/fault descriptors.
- `raw/windows.jsonl` — every window (including warm-up) with all request records and
  client token timestamps.
- `raw/requests.jsonl` — flattened request rows for external analysis.
- `summary.json`, `cells.csv`, `windows.csv`, `SUMMARY.md`.

## Reference values from the collected campaign

These are the archived Qwen3-32B TP=8 results; they are not produced by the mock backend.
They are useful as sanity checks for the real backend and as a reference for reviewers.

| Context | X TTFT p50 R→HR | All SLO R→HR | Goodput B R→HR |
| --- | ---: | ---: | ---: |
| 16K | 1.60 → 1.17 s | 72/84 → 73/84 | 0.208 → 0.212 req/s |
| 32K | 2.66 → 1.21 s | 71/84 → 73/84 | 0.202 → 0.210 |
| 64K | 6.37 → 1.66 s | 48/84 → 73/84 | 0.132 → 0.209 |
| 128K | 19.20 → 2.55 s | 31/84 → 73/84 | 0.072 → 0.202 |

The campaign's frozen pair was Core `409ebdfc92` + Ascend `557a7d60e`, Qwen3-32B,
Ascend 910C TP=8, `LBNHC`, `smallbucket`/`FULL`. The default config in this repo
matches those parameters. H0 was blocked by the upstream external-KV device-buffer
registration failure; numerical correctness is a separate qualification gate.

## Interpretation limits

Synthetic frozen trace, one model/one node; five windows are repeated observations from
one continuous run, not five independent engine restarts; the Low-tier holdout is the only
out-of-sample check; H0 is blocked; output equivalence is FAIL/UNKNOWN. The result is a
paired performance characterization, not a production qualification.