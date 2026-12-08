# Metrics and cohorts

## Joint SLO

A request **conforms** iff all three are true:

1. it completed the requested number of output tokens;
2. `TTFT <= ttft_limit_ms`;
3. `TPOT <= tpot_limit_ms`.

`TTFT` is the time from the client sending the request to receiving its first generated
token. `TPOT` is `(last_token - first_token) / (n_tokens - 1)`. EOS is disabled; a
request always generates exactly `gen_tokens` unless it errors.

Thresholds are frozen per context tier and must not be changed after measurement:

| Context | TTFT | TPOT |
| --- | ---: | ---: |
| 16K | 3000 ms | 130 ms |
| 32K | 3600 ms | 135 ms |
| 64K | 4400 ms | 140 ms |
| 128K | 8250 ms | 160 ms |

## Cohorts

- **all** — every offered request in the measured window (background H, decode anchors
  D0/D1, prefill anchor P, focal X). The denominator is fixed by the trace, not by
  completion.
- **healthy** — every offered request except X. This is the "what happens to neighbours"
  cohort.
- **X** — the single focal request whose external KV prefix is missing (or clean in H1/H2).

## Goodput

Two definitions are reported side by side:

- **A (offered-window goodput)** = SLO-passing offered requests / fixed arrival-window
  duration. For one window that is `arrival_span_s` (55 s); for five measured windows
  it is 275 s.
- **B (drain-inclusive goodput)** = SLO-passing offered requests / sum of the observed
  window durations, including the drain after the last arrival.

Goodput A prevents a slow drain from making a policy look better by shrinking the
denominator. Goodput B exposes the real cost of draining outstanding requests.

## ITL

ITL is the set of gaps between consecutive token emissions of one request. The campaign
also reports a **window-level `itl_disruption`** aggregate (all requests) and a
**D0/D1 decode-gap** diagnostic (gaps overlapping the first 25 s after X). The latter is
computed from client token timestamps; it is not an SLO metric.

## What not to mix

- H0 (upstream external-KV baseline) is blocked; it is never substituted by the
  candidate pair.
- H1/H2 are no-fault controls; R/HR are faulted. Do not pool them.
- Mock-backend output is synthetic; it is not evidence.
