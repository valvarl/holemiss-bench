# Generating the six Ascend RFC figures

One command builds all six Experiment-1 figures from a run or a frozen dataset:

```bash
pip install -e ".[plot]"
holemiss-bench figures --input <run-or-dataset> --out <output-dir>
```

`--input` auto-detects:

- a **benchmark run directory** containing `run.json` and `raw/windows.jsonl`
  (the normal path; every plotted value is recomputed from request records);
- a **canonical dataset directory** containing `cells.csv`, `windows.csv`, `itl.csv`,
  `decode.csv` and `manifest.json` (used for regression reproduction).

It writes:

| File | RFC figure | Input/calculation |
| --- | --- | --- |
| `ascend-exp1-ttft.png` | Fig. 1 | X TTFT per window; median/min/max per cell; H2 no-fault reference |
| `ascend-exp1-slo-goodput.png` | Fig. 2 | joint SLO `pass_all/off_all`; goodput B `pass_all/sum(obs_s)` |
| `ascend-exp1-position.png` | Fig. 3 | main mid (50%) + position q1/q3 (25%/75%) cells |
| `ascend-exp1-sensitivity.png` | Fig. 4 | 32K/64K contiguous size and disjoint-region sweeps |
| `ascend-exp1-itl.png` | Fig. 5 | pooled consecutive-token gaps per cell; p99 and max |
| `ascend-exp1-decode-timing.png` | Fig. 6 | D0/D1 client token timestamps; gaps intersecting X+25 s |

`figures.json` records the source manifest, the input/output paths, and the computed
128K High values (X TTFT p50, SLO, goodput B, pooled ITL p99/max, decode-gap medians).
No published measurement is hard-coded in the plotting module; data comes from the input.

## Frozen regression dataset

`tests/data/frozen-exp1/` is a 84 KB canonical extract of the published Experiment-1
data sheet. It contains 88 cells, 440 windows, 48 ITL cells, 24 healthy rows and 120
D0/D1 window summaries. Reproduce the published figures with:

```bash
holemiss-bench figures --input tests/data/frozen-exp1 --out figures/frozen-exp1
```

Expected computed values for 128K High (printed in `figures.json`):

| Arm | X TTFT p50 | all SLO | goodput B | ITL p99 | ITL max | gaps >250 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R | 19195.550028 ms | 31/84 = 0.369048 | 0.072080 req/s | 1975.620551 ms | 2552.206766 ms | 459 |
| HR | 2554.361780 ms | 73/84 = 0.869048 | 0.201779 req/s | 523.884351 ms | 1437.891809 ms | 306 |

## Partial slices

The generator accepts partial slices (for example a 128K High run). Contexts/loads with
data are plotted; figures whose geometry is absent (position or 32K/64K size/regions)
are emitted as a labelled placeholder instead of failing. All six files are still
produced, so the same command works for a slice and for the full matrix.

## Methods that must not drift

- X TTFT is measured from the actual client send to the first token; cell p50 is the
  median across measured windows; min/max are observed ranges.
- SLO is the frozen joint predicate (complete + TTFT limit + TPOT limit); the
  denominator is offered requests.
- Goodput B uses the sum of observed drain-inclusive window durations.
- ITL pools consecutive-token gaps within each request over the measured windows. The
  runner records one timestamp per output chunk; tokens within the same chunk share that
  timestamp. Multi-token chunks therefore contribute zero-length gaps within the chunk,
  and the figures cannot resolve individual token times there. Check chunking before
  comparing ITL across backends.
- Decode timing takes consecutive-token gaps that intersect [X send, X send + 25 s] and
  keeps the full gap duration at the boundary. For each window the larger D0/D1 p95 and
  the larger D0/D1 maximum are used; the longest gap supplies start/end times.
