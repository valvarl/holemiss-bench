"""Canonical Experiment-1 data frames used by the RFC figure generator.

Inputs:
  * a benchmark run directory (run.json + raw/windows.jsonl) - the normal path:
    every plotted quantity is computed from request records;
  * a frozen canonical dataset directory (cells.csv, windows.csv, itl.csv,
    decode.csv) - regression reproduction of the published RFC figures.

No numbers are copied from the RFC into this module. The frozen dataset is data,
not code; the run path recomputes the same quantities from raw client records.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from .config import profile as get_profile
from .analysis import window_metrics_from_dict
from .metrics import itl_gaps_ms
from .utils import percentile


@dataclass
class Dataset:
    data: Any
    summary: Any
    itl: Any
    decode: Any
    manifest: dict[str, Any]


def load_dataset(path: str) -> Dataset:
    """Load a run directory or a frozen canonical dataset."""
    if os.path.isdir(os.path.join(path, "raw")) and os.path.exists(os.path.join(path, "run.json")):
        return export_run(path)
    missing = [name for name in ("cells.csv", "windows.csv", "itl.csv", "decode.csv")
               if not os.path.exists(os.path.join(path, name))]
    if missing:
        raise FileNotFoundError(
            "not a run directory and not a canonical dataset: %s (missing %s)" % (path, ", ".join(missing)))
    import pandas as pd

    cells = pd.read_csv(os.path.join(path, "cells.csv"))
    windows = pd.read_csv(os.path.join(path, "windows.csv"), dtype={"trace": "string"})
    itl = pd.read_csv(os.path.join(path, "itl.csv"))
    decode = pd.read_csv(os.path.join(path, "decode.csv"), dtype={"trace_lock": "string"})
    data = windows.merge(cells, on=["cell_id", "set_id"], validate="many_to_one")
    summary = _summarise(data, cells)
    with open(os.path.join(path, "manifest.json")) as fh:
        manifest = json.load(fh)
    return Dataset(data=data, summary=summary, itl=itl, decode=decode, manifest=manifest)


def _set_id(kind: str, ctx: str, load: str, hole: str) -> str:
    letter = {"low": "L", "moderate": "M", "high": "H"}[load]
    short = ctx.replace("K", "")
    if kind == "main":
        return "M%s%s_mid" % (short, letter)
    if kind == "position":
        return "P%s%s_%s" % (short, letter, hole)
    if kind == "size":
        return "Z%s%s_%s" % (short, letter, hole.replace("size", "s"))
    if kind == "multiregion":
        return "G%s%s_%s" % (short, letter, hole.replace("regions", "g"))
    return "%s_%s%s_%s" % (kind, short, letter, hole)


def _block_label(kind: str) -> str:
    return {"multiregion": "multi-region"}.get(kind, kind)


def _ranges(blocks: list[int]) -> str:
    ranges: list[list[int]] = []
    for block in blocks:
        lo, hi = block * 128, (block + 1) * 128
        if ranges and ranges[-1][1] == lo:
            ranges[-1][1] = hi
        else:
            ranges.append([lo, hi])
    return "|".join("%d-%d" % (lo, hi) for lo, hi in ranges)


def _cells_from_plan(cfg: dict[str, Any], plan_cells: list[dict[str, Any]]):
    import pandas as pd

    rows = []
    for cell in plan_cells:
        profile = get_profile(cfg, cell["profile"])
        ctx = str(profile["context"])
        kind = str(cell["kind"])
        load = str(cell["load"])
        arm = str(cell["arm"])
        hole = str(cell["hole"])
        blocks = [int(x) for x in cell.get("blocks", [])]
        rows.append({
            "cell_id": cell["id"],
            "block": _block_label(kind),
            "ctx": ctx,
            "cached_prefix": int(profile["cached_prefix_tokens"]),
            "load": load,
            "arm": arm,
            "set_id": _set_id(kind, ctx, load, hole),
            "hole_blocks": "|".join(str(x) for x in blocks) if blocks else "NA",
            "hole_tokens": len(blocks) * 128 if blocks else None,
            "hole_positions": _ranges(blocks) if blocks else "NA",
            "manifest_key": cell["id"],
        })
    return pd.DataFrame(rows)


def _summarise(data, cells):
    import pandas as pd

    for col in ("arr_s", "obs_s", "x_ttft_ms", "off_all", "pass_all", "off_h", "pass_h", "off_x", "pass_x"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    summary = data.groupby("cell_id", sort=False).agg(
        ttft_min=("x_ttft_ms", "min"),
        ttft_p50=("x_ttft_ms", "median"),
        ttft_max=("x_ttft_ms", "max"),
        obs_s=("obs_s", "sum"),
        arr_s=("arr_s", "sum"),
        off_all=("off_all", "sum"),
        pass_all=("pass_all", "sum"),
        off_h=("off_h", "sum"),
        pass_h=("pass_h", "sum"),
        off_x=("off_x", "sum"),
        pass_x=("pass_x", "sum"),
        x_pos=("x_pos", "median"),
    ).reset_index().merge(cells, on="cell_id", validate="one_to_one")
    summary["slo"] = summary.pass_all / summary.off_all
    summary["goodput_b"] = summary.pass_all / summary.obs_s
    summary["goodput_a"] = summary.pass_all / summary.arr_s
    return summary


def export_run(run_dir: str) -> Dataset:
    import pandas as pd

    with open(os.path.join(run_dir, "run.json")) as fh:
        run = json.load(fh)
    cfg = run["config"]
    cells = _cells_from_plan(cfg, run["cells"])
    cell_meta = {c["cell_id"]: c for c in cells.to_dict("records")}

    raw_windows = []
    with open(os.path.join(run_dir, "raw", "windows.jsonl")) as fh:
        for line in fh:
            if line.strip():
                raw_windows.append(json.loads(line))

    windows = []
    all_gaps: dict[str, list[float]] = {}
    decode_rows: list[dict[str, Any]] = []
    for raw in raw_windows:
        if raw.get("warmup"):
            continue
        profile = raw["profile"]
        ttft_limit = float(cfg["slo"][profile]["ttft_ms"])
        tpot_limit = float(cfg["slo"][profile]["tpot_ms"])
        metrics = window_metrics_from_dict(raw, ttft_limit, tpot_limit)
        cid = raw["cell_id"]
        meta = cell_meta[cid]
        windows.append({
            "cell_id": cid,
            "win": int(raw["window"]) + 1,
            "set_id": meta["set_id"],
            "trace": str(raw.get("trace_lock", ""))[:16],
            "arr_s": float(raw.get("arrival_span_s", 55.0)),
            "obs_s": float(metrics["duration_s"]),
            "x_ttft_ms": metrics["x_ttft_ms_p50"],
            "rec_ms": None,
            "x_pos": None,
            "off_all": int(metrics["all_n"]),
            "pass_all": int(metrics["all_pass"]),
            "off_h": int(metrics["healthy_n"]),
            "pass_h": int(metrics["healthy_pass"]),
            "off_x": int(metrics["x_n"]),
            "pass_x": int(metrics["x_pass"]),
        })
        gaps: list[float] = []
        for record in raw.get("requests", []):
            from .models import RequestRecord

            rr = RequestRecord(
                rid=record["rid"], role=record["role"], family=int(record.get("family", 0)),
                n_prompt=int(record.get("n_prompt", 0)), gen=int(record.get("gen", 0)),
                t_send_ns=int(record.get("t_send_ns", 0)),
                chunks=[(int(c[0]), int(c[1])) for c in record.get("chunks", [])],
                token_ids=[], error=record.get("error"), finish=record.get("finish"),
            )
            gaps.extend(itl_gaps_ms(rr))
        all_gaps[cid] = gaps
        if raw.get("kind") == "main" and raw.get("arm") in ("R", "HR"):
            decode_rows.extend(_decode_rows(raw))

    data = pd.DataFrame(windows).merge(cells, on=["cell_id", "set_id"], validate="many_to_one")
    summary = _summarise(data, cells)
    itl_rows = []
    for cid, gaps in all_gaps.items():
        if not gaps:
            continue
        meta = cell_meta[cid]
        itl_rows.append({
            "ctx": meta["ctx"], "load": meta["load"], "arm": meta["arm"],
            "n_gaps": len(gaps),
            "p50_ms": percentile(gaps, 50), "p95_ms": percentile(gaps, 95),
            "p99_ms": percentile(gaps, 99), "max_ms": max(gaps),
            "gaps_gt_250ms": sum(1 for g in gaps if g > 250.0),
            "submissions": int(data.loc[data.cell_id == cid, "off_all"].sum()),
            "actual_timing_match": None,
        })
    itl = pd.DataFrame(itl_rows)
    decode = pd.DataFrame(decode_rows)
    manifest = {
        "kind": "benchmark-run",
        "run_dir": os.path.abspath(run_dir),
        "cells": len(cells),
        "windows": len(windows),
        "itl": len(itl),
        "decode": len(decode),
        "config_sha256": run.get("config_sha256"),
        "backend": run.get("backend"),
    }
    return Dataset(data=data, summary=summary, itl=itl, decode=decode, manifest=manifest)


def _decode_rows(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Compute per-window D0/D1 gap statistics from client token timestamps."""
    x = next((r for r in raw.get("requests", []) if r.get("role") == "X"), None)
    if x is None:
        return []
    t0 = int(x["t_send_ns"])
    anchors = [r for r in raw.get("requests", []) if r.get("role") == "D"]
    if not anchors:
        return []
    per_anchor = []
    for anchor in anchors:
        times: list[int] = []
        for ts, count in anchor.get("chunks", []):
            times.extend([int(ts)] * int(count))
        times.sort()
        gaps = []
        for i in range(len(times) - 1):
            start, end = times[i], times[i + 1]
            if start < t0 + 25_000_000_000 and end > t0:
                gaps.append((end - start, start, end))
        if not gaps:
            continue
        vals = [g[0] / 1e6 for g in gaps]
        per_anchor.append((percentile(vals, 95), max(g[0] for g in gaps) / 1e6,
                           max(gaps, key=lambda g: g[0]), len(gaps)))
    if not per_anchor:
        return []
    longest = max(per_anchor, key=lambda a: a[1])
    return [{
        "ctx": raw["profile"].replace("qwen32b-", "").upper(),
        "load": raw["load"],
        "arm": raw["arm"],
        "window": int(raw["window"]) + 1,
        "trace_lock": str(raw.get("trace_lock", "")),
        "run": raw["cell_id"],
        "n_gaps": max(a[3] for a in per_anchor),
        "itl_p95_ms": max(a[0] for a in per_anchor),
        "itl_max_ms": longest[1],
        "max_gap_start_ms": (longest[2][1] - t0) / 1e6,
        "max_gap_end_ms": (longest[2][2] - t0) / 1e6,
    }]