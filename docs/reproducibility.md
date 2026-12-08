# Reproducibility and provenance

## What is frozen

- Trace identities and arrival offsets per (profile, load, hole, window).
- SLO thresholds per context.
- The cell matrix and arm definitions.
- The configuration file content hash; `run.json` records it.

The runner writes a trace lock per window. Matched arms must have identical trace locks;
`analyze` does not silently merge mismatches.

## What is not frozen in this repository

- Actual model weights and tokenizer (set `HOLEMISS_MODEL`).
- The benchmark generates deterministic synthetic token ids; prompt lengths, block identity and cache keys, not vocabulary values, drive the comparison.
- The Holemiss runtime/fault fixture (see `fault-injection.md`).

## Reference campaign identity

Core `409ebdfc92ac4d134a10de598917f321c9672ae9` (tree `ec2104c32f0ce6a40258d2e9958208175e00c27d`),
Ascend `557a7d60e05868c73f93ed247703c2b2936a3470` (tree `3b823d9336ff91c00ac608afb2d5e2faf8d2b999`),
Qwen3-32B, Ascend 910C TP=8. Full frozen manifests and the 440-window data sheet live in
the Holemiss handoff archive, not in this code repository.

## Reporting a run

Attach `plan.json`, `summary.json`, `cells.csv`, `windows.csv` and the config file
(or their hashes). Keep `raw/` if the claim depends on ITL/D0-D1 timestamps. State the
backend and the runtime commit/tree; mock runs must be labelled synthetic.