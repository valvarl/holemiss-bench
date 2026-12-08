# Backends

## mock

Standard library only. Simulates token timestamps with deterministic, plausible values.
It validates the trace, scheduler, SLO/cohort/goodput and analysis code. **Never quote
mock numbers as results.** Default `time_scale=0.001` so smoke runs finish in seconds.

## asyncllm

The measured path. Requires the pinned vLLM/vLLM-Ascend environment with the Holemiss
patches. The backend drives `AsyncLLM` in-process with `detokenize=False` and
`RequestOutputKind.DELTA`, so every token has a client timestamp.

Engine identity used by the campaign defaults:

```text
Qwen3-32B, TP=8, Ascend 910C
layout LBNHC (token-major), smallbucket graph config, FULL
async_scheduling=True, load_async=True
AscendStoreConnector + Mooncake, HBM tier, SSD offload disabled
```

The runtime must expose the fault fixture contract (see `fault-injection.md`). Set
`HOLEMISS_MODEL` and `HOLEMISS_FAULT_DIR`.

## http

Any OpenAI-compatible vLLM server. Useful for portability smoke tests. It cannot arm a
failed GET; faulted cells fail fast. Requires `httpx`.

## Adding a backend

Implement `Backend.start/stop/populate/generate` and return `RequestRecord` with
client-side `t_send_ns` and `chunks=[(timestamp_ns, token_count), ...]`. Do not
fabricate chunks; the SLO/ITL code depends on actual emission times.
