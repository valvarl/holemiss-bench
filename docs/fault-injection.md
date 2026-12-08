# Fault-injection contract

The harness deliberately does not import connector or worker internals. It writes an
arming record and waits for an acknowledgement; a runtime fixture performs the actual
failed GET.

## Files

In `backend.fault.directory`:

```json
// arm-0001.json
{"seq": 1, "cell_id": "main/qwen32b-128k/high/HR/mid", "window": 0,
 "blocks": [507], "backend": "asyncllm", "kind": "failed_get", "armed_ns": 0}
```

The runtime replies with:

```json
// ack-0001.json
{"status": "injected", "rank": 0, "writer_finished": true}
```

Statuses: `injected`, `failed`, `refused`, `ambiguous`, `timeout`. A timeout or
non-injected status invalidates the measured window; it is never treated as a silent
success. `blocks` are logical 128-token prefix blocks; the runtime maps them to store
keys for the selected rank.

## Reference runtime

The Holemiss patched stack consumes a per-step fault fixture (the existing V6 harness
writes `v<N>.arm` signal files with victim keys). This repository keeps the portable
`arm-*.json` contract so an external developer can wire a custom adapter without copying
connector internals. For the exact V6 behavior, see the private reference implementation
in `holemiss_bench/backends/asyncllm.py` and the runtime's fixture code.

## What a real adapter must do

1. Map logical block ids to the victim object keys for the same request/load attempt/rank.
2. Arm the failed GET before X is submitted (the harness arms at `t_X - fault_lead_s`).
3. Acknowledge only after the fault is actually installed; report `ambiguous` if the
   writer/ownership state is not certifiable.
4. Record expected bytes, delivered bytes, writer-finished, retained blocks and outcome
   for Experiment 2.
