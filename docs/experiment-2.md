# Experiment 2 — qualification scenarios

## Question

Does the AscendStore evidence path correctly report a failed external read, certify the
blocks it can retain, and fall back when ownership is ambiguous? The original E2 baseline
was **DOCUMENTED BLOCKED** (`-800/TRANSFER_FAIL` PUT failures and teardown #6008); this
directory is the repeatable qualification plan, not a claim that the blocker is fixed.

## Scenarios

| Scenario | Fault | Expected outcome |
| --- | --- | --- |
| `clean_read` | no | external hit; complete; reference token ids |
| `failed_get_retained` | one 128-token block | missing range reported; retained blocks certified; request completes |
| `ambiguous_fallback` | failed/ambiguous | ownership uncertain; fall back to recompute rather than reusing unverified bytes |
| `disjoint_two_regions` | two disjoint blocks | both ranges reported; valid blocks between them retained |

Each scenario is repeated `qualification.requests_per_scenario` (default 500) times.
Evidence fields expected from the runtime are listed in the config: request_id,
load_attempt, rank, block_id, expected/delivered bytes, writer_finished, retained_blocks,
outcome. Token ids from a clean reference are compared when enabled.

## Defaults

The defaults mirror the E2 observation: TP=2, 32K context, 20,000 keys registered,
SSD offload enabled (HBM+SSD tier), promotion off, one warm-up and one measured window.
The original E2 run used a dedicated TP=2 pair; H0/RoCE evidence is a separate class.

## Commands

```bash
# CPU-only smoke (mock; not evidence)
holemiss-bench qualify exp2 --config experiments/exp2-qualification/config.yaml \
  --backend mock --quick --out runs/exp2-smoke

# Real qualification
export HOLEMISS_MODEL=/path/to/model
export HOLEMISS_FAULT_DIR=/tmp/holemiss-faults
holemiss-bench qualify exp2 --config experiments/exp2-qualification/config.yaml \
  --backend asyncllm --repeat 500 --out runs/exp2
```

## What still needs the real stack

- actual Mooncake/SSD writes and reads;
- writer-lifetime/teardown and cancellation;
- evidence fields (load attempt, rank, block, bytes, writer_finished);
- token equality against an uncached reference.

The mock backend exercises only the harness bookkeeping.