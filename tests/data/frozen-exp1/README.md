# Frozen Experiment-1 regression fixture

This directory is a canonical extract of the published Ascend RFC Experiment-1 data sheet.
It is **data**, not code; the figure generator reads it to reproduce the published numbers.

Contents:

| File | Rows | Source |
| --- | ---: | --- |
| `cells.csv` | 88 | 88-cell configuration table |
| `windows.csv` | 440 | measured windows |
| `healthy.csv` | 24 | H1/H2 healthy cohort summary |
| `itl.csv` | 48 | whole-window ITL aggregates from CORRECTIONS.json |
| `decode.csv` | 120 | D0/D1 per-window gap summaries (from the 240-anchor extract) |
| `manifest.json` | - | counts and SHA-256 of the source exports |

Source hashes:

- experiment1-rfc-data.md: `b1748f64728ab6e3f3dfc599a6388ae726ab9d03ce9ce6f03077e218e4fd5b52`
- EXPERIMENT1-DECODE-ITL.md: `894ccb1fa42210a5583da3e0a5e5a93fb679e95cc6b14a19ec8ec9945ec52c93`
- CORRECTIONS.json: `4415bfbd8f242f41b2bc2af37f85844503083351f75c0a8c4009a19eb92a852b`

No paths from the measurement host are embedded. The dataset is intentionally small so
CI can run the figure command on CPU without the NPU, model or raw run archive.
