# Experiment 1 — SLO campaign

The full protocol and reference values are in [../../docs/experiment-1.md](../../docs/experiment-1.md).

## Defaults

- Main: 4 contexts × 3 loads × 4 arms (H1/H2/R/HR) = 48 cells.
- Sensitivity: position (16), size (12), disjoint regions (12) = 40 cells.
- 1 warm-up + 5 measured windows per cell; total 88 cells / 440 measured windows.
- H0 is BLOCKED and excluded (12 cells are not fabricated).
- Qwen3-32B, TP=8, LBNHC, smallbucket/FULL, async scheduling/loading enabled.

## Run

```bash
# CPU smoke of the pipeline (mock; not evidence)
BACKEND=mock ./run.sh --matrix main --limit 4 --out runs/exp1-smoke
./analyze.sh runs/exp1-smoke
holemiss-bench figures --input runs/exp1-smoke --out figures/exp1-smoke

# Full real campaign
BACKEND=asyncllm ./run.sh --matrix all --out runs/exp1
./analyze.sh runs/exp1
```

Environment for real runs: `HOLEMISS_MODEL` and `HOLEMISS_FAULT_DIR`; the runtime must implement the fault contract.

## Repeat only 128K High

From the repository root, preview the faulted R/HR slice, then run it on the target
Ascend stack:

```bash
slice=(--config experiments/exp1-slo-campaign/config.yaml --matrix main
       --profile qwen32b-128k --load high --arm R --arm HR)
holemiss-bench plan exp1 "${slice[@]}"
holemiss-bench run exp1 "${slice[@]}" --backend asyncllm --out runs/exp1-128k-high
holemiss-bench figures --input runs/exp1-128k-high --out figures/exp1-128k-high
```

The plan should show two cells and ten measured windows. Include `--arm H1 --arm H2`
for the matched no-fault controls. Install `.[plot]` to generate figures; panels
that require other cells are marked as unavailable.
