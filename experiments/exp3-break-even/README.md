# Experiment 3 — break-even scan

The protocol is in [../../docs/experiment-3.md](../../docs/experiment-3.md).

## Defaults

- Contexts: 32K / 64K / 128K; Moderate load; R and HR; five measured windows.
- One 128-token hole at tail distances 128, 256, 512, 1024, 2048, 4096, 8192 tokens.
- Total 42 cells / 210 measured windows.
- Ratio = recompute TTFT / repair TTFT; <=1 is break-even.

## Run

```bash
# CPU smoke (a few cells)
BACKEND=mock ./run.sh --limit 4 --out runs/exp3-smoke
./analyze.sh runs/exp3-smoke

# Full real scan
BACKEND=asyncllm ./run.sh --out runs/exp3
./analyze.sh runs/exp3
```
