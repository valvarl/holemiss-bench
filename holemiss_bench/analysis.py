"""Summarise a benchmark run into CSV/JSON/Markdown."""

from __future__ import annotations

import csv
import json
import os
import re
from collections import defaultdict
from typing import Any

from .metrics import aggregate_cell, window_metrics
from .utils import p50, write_json


def _load_jsonl(path: str) -> list[dict[str, Any]]:
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _thresholds(cfg: dict[str, Any], profile: str) -> tuple[float, float]:
    entry = cfg["slo"][profile]
    return float(entry["ttft_ms"]), float(entry["tpot_ms"])


def _valid_window(w: dict[str, Any]) -> bool:
    if w.get("warmup"):
        return False
    status = str(w.get("fault_status") or "none")
    return status in ("none", "injected", "ambiguous")


def analyze_run(run_dir: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if cfg is None:
        with open(os.path.join(run_dir, "run.json"), "r", encoding="utf-8") as fh:
            cfg = json.load(fh)["config"]
    raw_windows = _load_jsonl(os.path.join(run_dir, "raw", "windows.jsonl"))
    window_rows: list[dict[str, Any]] = []
    for w in raw_windows:
        if not _valid_window(w):
            continue
        ttft, tpot = _thresholds(cfg, w["profile"])
        metrics = window_metrics_from_dict(w, ttft, tpot)
        window_rows.append(metrics)

    by_cell: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in window_rows:
        by_cell[row["cell_id"]].append(row)

    cell_rows = []
    for cell_id, rows in sorted(by_cell.items()):
        arrival = float(rows[0].get("arrival_span_s", 55.0))
        cell = aggregate_cell(rows, arrival)
        cell["hole"] = rows[0].get("hole")
        cell["kind"] = rows[0].get("kind")
        cell_rows.append(cell)

    # Pool cells with the same (kind, profile, load, arm, hole): in the main matrix
    # each is one cell; sensitivity intentionally keeps holes separate.
    groups: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for row in window_rows:
        groups[(row["kind"], row["profile"], row["load"], row["arm"], row["hole"])].append(row)
    group_rows = []
    for key, rows in sorted(groups.items()):
        agg = aggregate_cell(rows, float(rows[0].get("arrival_span_s", 55.0)))
        agg["kind"], agg["profile"], agg["load"], agg["arm"], agg["hole"] = key
        group_rows.append(agg)

    summary = {
        "run_dir": os.path.abspath(run_dir),
        "cells": cell_rows,
        "groups": group_rows,
        "windows": window_rows,
        "counts": {
            "windows": len(window_rows),
            "cells": len(cell_rows),
            "groups": len(group_rows),
        },
    }
    write_json(os.path.join(run_dir, "summary.json"), summary)
    _write_csv(os.path.join(run_dir, "windows.csv"), window_rows)
    _write_csv(os.path.join(run_dir, "cells.csv"), cell_rows)
    if any(row.get("kind") == "break_even" for row in window_rows):
        summary["break_even"] = _break_even(window_rows)
        write_json(os.path.join(run_dir, "summary.json"), summary)
        write_json(os.path.join(run_dir, "break_even.json"), summary["break_even"])
        _write_markdown_break_even(run_dir, summary)
    else:
        _write_markdown(run_dir, summary)
    return summary


def window_metrics_from_dict(w: dict[str, Any], ttft_ms: float, tpot_ms: float) -> dict[str, Any]:
    """Recompute metrics from the serialized raw window (same definitions as runner)."""
    from .models import RequestRecord, WindowRecord

    reqs = []
    for r in w.get("requests", []):
        reqs.append(RequestRecord(
            rid=r["rid"], role=r["role"], family=int(r.get("family", 0)),
            n_prompt=int(r.get("n_prompt", 0)), gen=int(r.get("gen", 0)),
            t_send_ns=int(r.get("t_send_ns", 0)),
            chunks=[(int(x[0]), int(x[1])) for x in r.get("chunks", [])],
            token_ids=[int(x) for x in r.get("token_ids", [])],
            error=r.get("error"), finish=r.get("finish"),
            num_cached_tokens=r.get("num_cached_tokens"),
            fault_blocks=tuple(r.get("fault_blocks", [])),
            backend=str(r.get("backend", "")),
            extra=dict(r.get("extra", {})),
        ))
    wr = WindowRecord(
        cell_id=w["cell_id"], kind=w.get("kind", ""), profile=w["profile"], load=w["load"],
        arm=w["arm"], policy=w.get("policy", ""), hole=w.get("hole", ""), window=int(w["window"]),
        warmup=bool(w.get("warmup")), trace_lock=w.get("trace_lock", ""),
        scheduled_requests=int(w.get("scheduled_requests", len(reqs))),
        arrival_span_s=float(w.get("arrival_span_s", 55.0)),
        started_ns=int(w.get("started_ns", 0)), ended_ns=int(w.get("ended_ns", 1)),
        fault_status=w.get("fault_status"), requests=reqs,
    )
    out = window_metrics(wr, ttft_ms, tpot_ms)
    out["arrival_span_s"] = wr.arrival_span_s
    return out


def _write_csv(path: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("")
        return
    fields = []
    for row in rows:
        for key in row:
            if key != "requests" and key not in fields:
                fields.append(key)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in fields})


def _break_even(window_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # One ratio per (profile, distance) using median X TTFT over five windows.
    grouped: dict[tuple[str, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in window_rows:
        if row.get("kind") != "break_even":
            continue
        match = re.search(r"tail(\d+)", str(row.get("hole")))
        if not match:
            continue
        distance = int(match.group(1))
        if row.get("x_ttft_ms_p50") is not None:
            grouped[(row["profile"], distance)][row["arm"]].append(float(row["x_ttft_ms_p50"]))
    out = []
    for (profile, distance), arms in sorted(grouped.items()):
        if "R" not in arms or "HR" not in arms or not arms["R"] or not arms["HR"]:
            continue
        rec = p50(arms["R"])
        rep = p50(arms["HR"])
        out.append({
            "profile": profile,
            "tail_distance_tokens": distance,
            "recompute_ttft_ms_p50": rec,
            "repair_ttft_ms_p50": rep,
            "ratio_recompute_over_repair": (rec / rep) if rep else None,
            "break_even": bool(rec is not None and rep is not None and rec <= rep),
            "windows": len(arms["R"]),
        })
    return out


def _write_markdown(run_dir: str, summary: dict[str, Any]) -> None:
    lines = ["# Holemiss benchmark run", ""]
    lines.append("Run directory: `%s`" % run_dir)
    lines.append("Counts: %s" % summary["counts"])
    lines.append("")
    lines.append("## Per-configuration summary")
    lines.append("")
    lines.append("| kind | profile | load | arm | windows | all SLO | X TTFT p50 ms | goodput A | goodput B |")
    lines.append("| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |")
    for row in summary["groups"]:
        lines.append("| %s | %s | %s | %s | %d | %s | %s | %s | %s |" % (
            row.get("kind"), row.get("profile"), row.get("load"), row.get("arm"), row.get("windows", 0),
            _fmt(row.get("all_attainment")), _fmt(row.get("x_ttft_ms_p50")),
            _fmt(row.get("goodput_a_rps")), _fmt(row.get("goodput_b_rps")),
        ))
    lines.append("")
    lines.append("Mock backend results are synthetic and must not be quoted as evidence.")
    lines.append("")
    with open(os.path.join(run_dir, "SUMMARY.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def _write_markdown_break_even(run_dir: str, summary: dict[str, Any]) -> None:
    lines = ["# Holemiss Experiment 3 — break-even scan", ""]
    lines.append("| profile | tail distance (tokens) | recompute TTFT p50 ms | repair TTFT p50 ms | ratio R/HR | break-even |")
    lines.append("| --- | ---: | ---: | ---: | ---: | --- |")
    for row in summary.get("break_even", []):
        lines.append("| %s | %d | %s | %s | %s | %s |" % (
            row["profile"], row["tail_distance_tokens"], _fmt(row["recompute_ttft_ms_p50"]),
            _fmt(row["repair_ttft_ms_p50"]), _fmt(row["ratio_recompute_over_repair"]),
            "yes" if row["break_even"] else "no",
        ))
    lines.append("")
    with open(os.path.join(run_dir, "SUMMARY.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def _fmt(value: Any) -> str:
    if value is None:
        return "NA"
    try:
        return "%.6g" % float(value)
    except (TypeError, ValueError):
        return str(value)