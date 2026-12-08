# Architecture

```text
config.yaml
   |
   v
plan_cells() ──> Cell list (kind/profile/load/arm/hole/fault blocks)
   |
   v
run_cells()
   |-- make_backend() ──> mock | AsyncLLM | HTTP
   |-- populate(prefix)  (external KV prefix)
   |-- for each window:
   |     make_schedule() ──> deterministic H/D/P/X requests + trace lock
   |     FaultController.arm() at X - 1 s (faulted arms)
   |     backend.generate() for every request (client token timestamps)
   |     WindowRecord ──> raw/windows.jsonl, raw/requests.jsonl
   |
   v
analyze_run() ──> summary.json, cells.csv, windows.csv, SUMMARY.md
```

## Code map

| Module | Responsibility |
| --- | --- |
| `config.py` | YAML loader, `${ENV:-default}` expansion, validation. |
| `schedule.py` | Deterministic 55 s trace: Poisson H, D0/D1, P, X, holes, trace lock. |
| `runner.py` | Cell planner and per-window executor (one engine per cell). |
| `fault.py` | Portable arm/ack contract; mock no-op and external-dir controller. |
| `metrics.py` | TTFT/TPOT, joint SLO, cohorts, goodput A/B, ITL. |
| `analysis.py` | Aggregation and CSV/JSON/Markdown reports; break-even report. |
| `canonical.py` | Canonical Experiment-1 frames from a run or frozen dataset. |
| `figures.py` | Six Ascend RFC figures (Matplotlib) from canonical frames. |
| `backends/` | mock (CPU), asyncllm (measured), http (portable). |
| `qualification.py` | Experiment 2 scenario loop and token-equality bookkeeping. |

## Invariants

- A cell is one engine run; warm-up and five measured windows are sequential.
- Schedule identity is arm-independent: H1/H2/R/HR in one matched set share the
  request ids, offsets, prompt hashes and hole geometry. Only policy/fault differ.
- The matrix plan has no fabricated H0 cells; blocked arms are explicit in config.
- Mock results are synthetic; real evidence requires the `asyncllm` backend and the
  Holemiss runtime with a fault fixture.

## Extension points

- New backend: implement `Backend.start/stop/populate/generate`.
- New fault transport: extend `FaultController` and document arm/ack files.
- New experiment: add a `kind` to `plan_cells` and a config under `experiments/`.