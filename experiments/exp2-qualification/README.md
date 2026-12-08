# Experiment 2 — qualification scenarios

The full protocol and the original E2 blocker are in [../../docs/experiment-2.md](../../docs/experiment-2.md).

## Defaults

- TP=2, 32K context, 20,000 registered keys, SSD offload enabled, promotion off.
- Four scenarios: clean read, failed GET with retained blocks, ambiguous fallback,
  disjoint two-region span.
- 500 requests per scenario (default); one warm-up + one measured window.
- Token ids are compared against a clean reference when enabled.

## Run

```bash
# CPU-only bookkeeping smoke
BACKEND=mock ./run.sh --quick --out runs/exp2-smoke

# Real qualification
export HOLEMISS_MODEL=/path/to/model
export HOLEMISS_FAULT_DIR=/tmp/holemiss-faults
BACKEND=asyncllm ./run.sh --repeat 500 --out runs/exp2
```

`qualification.json` records each scenario and the evidence status. The mock backend
cannot qualify a real store or transport.
