# Holemiss benchmark

A reproducible benchmark for **selective KV-cache recovery** in external-KV serving
(Holemiss). It measures what happens to a request whose external KV prefix is partially
missing, and compares two policies on the same trace:

- **recompute** — discard the missing prefix and recompute the affected positions;
- **repair** — recompute only the missing span, reuse verified KV, and continue.

The benchmark is intentionally policy-agnostic. A backend adapter connects it to a
patched vLLM/vLLM-Ascend stack, a plain vLLM server, or the CPU-only mock backend used
for smoke tests and CI.

## What is in this repository

| Path | Purpose |
| --- | --- |
| `holemiss_bench/` | Trace generator, backends, fault contract, SLO/metric code, CLI, analysis. |
| `experiments/exp1-slo-campaign/` | Experiment 1: serving-impact campaign (TTFT, joint SLO, goodput, healthy overhead). |
| `experiments/exp2-qualification/` | Experiment 2: correctness/qualification scenarios (clean read, retained missing span, ambiguous fallback). |
| `experiments/exp3-break-even/` | Experiment 3: tail-distance break-even between repair and recompute. |
| `docs/` | Protocol definitions, architecture, backend/fault contract, metric definitions, figure reproduction, reproducibility notes. |
| `tests/` | CPU-only unit tests; no NPU or model is required. `tests/data/frozen-exp1/` is the small published-figure regression fixture. |

Each experiment directory has the same shape:

```text
README.md      what it measures and the exact command
config.yaml    defaults matching the campaign as closely as possible
run.sh         one-command wrapper around the Python CLI
analyze.sh     summarise the produced JSONL
```

## Quick start (no NPU, no model)

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

# Show the resolved plan (88 measured cells, 440 measured windows (12 H0 cells are BLOCKED and excluded))
holemiss-bench plan exp1 --config experiments/exp1-slo-campaign/config.yaml

# Run a tiny CPU-only smoke of the exact trace/metric pipeline
holemiss-bench run exp1 --config experiments/exp1-slo-campaign/config.yaml \
  --backend mock --matrix main --quick --out runs/exp1-smoke

holemiss-bench analyze runs/exp1-smoke
```

The mock backend is **only** a pipeline test: it synthesises timings and must never be
quoted as a performance result.

## Real run (NPU + patched stack)

The campaign was collected on the frozen pair:

- Core `409ebdfc92ac4d134a10de598917f321c9672ae9` (tree `ec2104c32f0ce6a40258d2e9958208175e00c27d`);
- vLLM-Ascend `557a7d60e05868c73f93ed247703c2b2936a3470` (tree `3b823d9336ff91c00ac608afb2d5e2faf8d2b999`);
- Qwen3-32B, Ascend 910C, TP=8, token-major `LBNHC`, `smallbucket` + `FULL`, `async_scheduling=True`, `load_async=True`;
- AscendStore + Mooncake, HBM tier, SSD offload disabled.

The adapter must be able to arm a failed GET for selected external-KV blocks. The contract
is in [docs/fault-injection.md](docs/fault-injection.md); the bundled reference adapter
expects the runtime to watch `$HOLEMISS_FAULT_DIR` (the Holemiss patched stack provides
this fixture). Set the paths and launch through the `asyncllm` backend:

```bash
export HOLEMISS_MODEL=/path/to/Qwen3-32B
export HOLEMISS_FAULT_DIR=/tmp/holemiss-faults
export VLLM_ASCEND_ENABLE_NZ=0

holemiss-bench run exp1 --config experiments/exp1-slo-campaign/config.yaml \
  --backend asyncllm --check

holemiss-bench run exp1 --config experiments/exp1-slo-campaign/config.yaml \
  --backend asyncllm --matrix main --out runs/exp1-main
```

The runner starts one engine per cell, replays one warm-up window and five measured
windows, and writes raw request/window records under `<out>/raw/` plus a
machine-readable `summary.json` and `windows.csv`.

## Defaults that match the collected campaign

The defaults in `experiments/exp1-slo-campaign/config.yaml` are the measured ones:

- 4 context tiers: 16K / 32K / 64K / 128K total context; cached prefixes
  15,232 / 31,616 / 64,384 / 129,920 tokens; 1,024 uncached suffix tokens; 128 output tokens.
- Loads: 0.075 / 0.15 / 0.225 requests/s (Low / Moderate / High), fixed 55 s arrival span.
- One warm-up + five measured windows per cell; fault armed at `t_X - 1.0 s`; X at 40 s;
  two decode anchors D0/D1 (256 tokens) 10 s before X; one uncached prefill anchor P at X.
- Frozen SLO: TTFT/TPOT (ms) 3000/130, 3600/135, 4400/140, 8250/160 for 16K/32K/64K/128K.
- Main matrix: 4 contexts × 3 loads × 4 measured arms (H1/H2/R/HR). H0 (upstream external-KV)
  is recorded as `BLOCKED` and is not fabricated. Sensitivity: position, hole size, disjoint regions.

See [docs/experiment-1.md](docs/experiment-1.md) for the exact protocol and
[docs/reproducibility.md](docs/reproducibility.md) for the evidence chain.

For a quick real comparison, see [Repeat only 128K High](experiments/exp1-slo-campaign/README.md#repeat-only-128k-high).

## RFC figures (all six, one command)

The six Ascend RFC Experiment-1 figures are generated from a benchmark run, not from
manually pasted tables:

```bash
pip install -e ".[plot]"
holemiss-bench figures --input runs/exp1-main --out figures/exp1
```

The command auto-detects either a benchmark run directory (`run.json` + `raw/windows.jsonl`)
or a frozen canonical dataset. It writes:

```text
ascend-exp1-ttft.png
ascend-exp1-slo-goodput.png
ascend-exp1-position.png
ascend-exp1-sensitivity.png
ascend-exp1-itl.png
ascend-exp1-decode-timing.png
figures.json            # input/source hashes + the computed 128K High values
```

For regression reproduction of the published figures, the small frozen dataset is in
`tests/data/frozen-exp1/`:

```bash
holemiss-bench figures --input tests/data/frozen-exp1 --out figures/frozen-exp1
```

That run must print the published 128K High values (R 19.195550 s, HR 2.554362 s,
SLO 31/84 and 73/84, goodput B 0.072080 and 0.201779 req/s). The generator contains no
copy of those numbers; they are read from the dataset or recomputed from raw requests.

## Backends

| Backend | Requires | Use |
| --- | --- | --- |
| `mock` | nothing (standard library) | CI, trace/metric validation, onboarding. Not evidence. |
| `asyncllm` | vLLM/vLLM-Ascend Python env + Holemiss patch | the real measured path. |
| `http` | any OpenAI-compatible vLLM server, optional `httpx` | smoke/portable integration; token timestamps arrive as SSE chunks. |

See [docs/architecture.md](docs/architecture.md) and [docs/backends.md](docs/backends.md).

## Scope

The default experiment asks a **performance** question: with the same frozen trace and
the same fault, how much TTFT/tail latency do in-flight requests pay under recompute
versus repair, and does the repair policy preserve joint SLO/goodput? It does not by
itself qualify async semantics, disjoint-span recovery, or token-level numerical
equality; those are separate gates (Experiment 2 and the Core/Ascend qualification plan).
The repository keeps those boundaries explicit and labels exploratory results accordingly.

## Licence

Apache-2.0. See [LICENSE](LICENSE).