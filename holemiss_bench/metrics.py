"""SLO, cohort and goodput definitions.

Joint SLO: a request conforms iff it completed the requested number of tokens and both
TTFT and TPOT are within the frozen per-context thresholds.

Cohorts: all offered requests, healthy (non-X), and the focal X request.
Goodput A: SLO-pass / fixed arrival window (sum of measured windows * arrival_span).
Goodput B: SLO-pass / observed window duration including drain.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .models import RequestRecord, WindowRecord
from .utils import p50, percentile


@dataclass
class RequestMetric:
    rid: str
    role: str
    ttft_ms: float | None
    tpot_ms: float | None
    complete: bool
    pass_slo: bool
    n_tokens: int
    n_chunks: int
    first_ns: int | None
    last_ns: int | None
    error: str | None


def request_metric(record: RequestRecord, ttft_limit_ms: float, tpot_limit_ms: float) -> RequestMetric:
    chunks = [(int(t), int(n)) for t, n in record.chunks if int(n) > 0]
    first = chunks[0][0] if chunks else None
    last = chunks[-1][0] if chunks else None
    n_tokens = sum(n for _t, n in chunks)
    complete = bool(record.error is None and n_tokens == int(record.gen))
    ttft_ms = (first - record.t_send_ns) / 1e6 if first is not None else None
    tpot_ms = ((last - first) / 1e6) / max(1, n_tokens - 1) if first is not None and last is not None and n_tokens > 1 else None
    ok = bool(
        complete
        and ttft_ms is not None
        and tpot_ms is not None
        and ttft_ms <= ttft_limit_ms
        and tpot_ms <= tpot_limit_ms
    )
    return RequestMetric(
        rid=record.rid,
        role=record.role,
        ttft_ms=ttft_ms,
        tpot_ms=tpot_ms,
        complete=complete,
        pass_slo=ok,
        n_tokens=n_tokens,
        n_chunks=len(chunks),
        first_ns=first,
        last_ns=last,
        error=record.error,
    )


def window_metrics(window: WindowRecord, ttft_limit_ms: float, tpot_limit_ms: float) -> dict[str, Any]:
    metrics = [request_metric(r, ttft_limit_ms, tpot_limit_ms) for r in window.requests]
    all_n = len(metrics)
    all_pass = sum(1 for m in metrics if m.pass_slo)
    healthy = [m for m in metrics if m.role != "X"]
    x = [m for m in metrics if m.role == "X"]
    healthy_n = len(healthy)
    healthy_pass = sum(1 for m in healthy if m.pass_slo)
    x_n = len(x)
    x_pass = sum(1 for m in x if m.pass_slo)
    duration_s = max(1e-9, (window.ended_ns - window.started_ns) / 1e9)
    x_ttft = p50([m.ttft_ms for m in x if m.ttft_ms is not None])
    x_tpot = p50([m.tpot_ms for m in x if m.tpot_ms is not None])
    return {
        "cell_id": window.cell_id,
        "kind": window.kind,
        "hole": window.hole,
        "profile": window.profile,
        "load": window.load,
        "arm": window.arm,
        "policy": window.policy,
        "window": window.window,
        "warmup": window.warmup,
        "trace_lock": window.trace_lock,
        "fault_status": window.fault_status,
        "duration_s": duration_s,
        "fault": bool(x and x[0].n_tokens and any(r.fault_blocks for r in window.requests)),
        "all_n": all_n,
        "all_pass": all_pass,
        "all_attainment": all_pass / all_n if all_n else None,
        "healthy_n": healthy_n,
        "healthy_pass": healthy_pass,
        "healthy_attainment": healthy_pass / healthy_n if healthy_n else None,
        "x_n": x_n,
        "x_pass": x_pass,
        "x_attainment": x_pass / x_n if x_n else None,
        "x_ttft_ms_p50": x_ttft,
        "x_tpot_ms_p50": x_tpot,
        "requests": [m.__dict__ for m in metrics],
    }


def aggregate_cell(windows: Iterable[dict[str, Any]], arrival_span_s: float) -> dict[str, Any]:
    rows = [w for w in windows if not w.get("warmup")]
    if not rows:
        return {}
    all_n = sum(int(w["all_n"]) for w in rows)
    all_pass = sum(int(w["all_pass"]) for w in rows)
    healthy_n = sum(int(w["healthy_n"]) for w in rows)
    healthy_pass = sum(int(w["healthy_pass"]) for w in rows)
    x_n = sum(int(w["x_n"]) for w in rows)
    x_pass = sum(int(w["x_pass"]) for w in rows)
    x_ttft = [w["x_ttft_ms_p50"] for w in rows if w.get("x_ttft_ms_p50") is not None]
    duration = sum(float(w["duration_s"]) for w in rows)
    fixed = arrival_span_s * len(rows)
    return {
        "cell_id": rows[0]["cell_id"],
        "kind": rows[0]["kind"],
        "hole": rows[0]["hole"],
        "profile": rows[0]["profile"],
        "load": rows[0]["load"],
        "arm": rows[0]["arm"],
        "policy": rows[0]["policy"],
        "windows": len(rows),
        "all_n": all_n,
        "all_pass": all_pass,
        "all_attainment": all_pass / all_n if all_n else None,
        "healthy_n": healthy_n,
        "healthy_pass": healthy_pass,
        "healthy_attainment": healthy_pass / healthy_n if healthy_n else None,
        "x_n": x_n,
        "x_pass": x_pass,
        "x_attainment": x_pass / x_n if x_n else None,
        "x_ttft_ms_p50": p50(x_ttft),
        "goodput_a_rps": all_pass / fixed if fixed else None,
        "goodput_b_rps": all_pass / duration if duration else None,
        "observation_s": duration,
        "fixed_arrival_s": fixed,
    }


def itl_gaps_ms(record: RequestRecord) -> list[float]:
    times: list[int] = []
    for ts, count in record.chunks:
        times.extend([int(ts)] * int(count))
    times.sort()
    return [(times[i + 1] - times[i]) / 1e6 for i in range(len(times) - 1)]


def itl_summary(record: RequestRecord) -> dict[str, Any]:
    gaps = itl_gaps_ms(record)
    if not gaps:
        return {"n_gaps": 0, "p95_ms": None, "max_ms": None}
    max_index = max(range(len(gaps)), key=lambda i: gaps[i])
    return {
        "n_gaps": len(gaps),
        "p95_ms": percentile(gaps, 95),
        "max_ms": gaps[max_index],
        "max_gap_index": max_index,
    }