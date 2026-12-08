"""Plan and execute Holemiss benchmark cells."""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import asdict
from typing import Any, Iterable

from .backends import make_backend
from .config import profile as get_profile
from .fault import FaultController, MockFaultController
from .metrics import window_metrics
from .models import Cell, Profile, RequestRecord, WindowRecord
from .schedule import make_schedule, resolve_blocks
from .utils import append_jsonl, canonical_json, safe_name, sha256_text, write_json


def arm_cfg(cfg: dict[str, Any], arm: str) -> dict[str, Any]:
    arms = cfg.get("arms") or {}
    if arm not in arms:
        raise KeyError("arm %r is not declared in config arms" % arm)
    entry = dict(arms[arm])
    entry.setdefault("policy", "recompute")
    entry.setdefault("fault", False)
    if entry.get("blocked"):
        raise ValueError("arm %s is marked BLOCKED and cannot be planned" % arm)
    return entry


def make_cell(cfg: dict[str, Any], kind: str, profile_name: str, load: str, arm: str, hole: str) -> Cell:
    profile_cfg = get_profile(cfg, profile_name)
    profile = Profile(
        name=profile_name,
        context=str(profile_cfg["context"]),
        cached_prefix_tokens=int(profile_cfg["cached_prefix_tokens"]),
        suffix_tokens=int(profile_cfg["suffix_tokens"]),
        gen_tokens=int(profile_cfg["gen_tokens"]),
        max_model_len=int(profile_cfg.get("max_model_len", 131072)),
        yarn=int(profile_cfg["yarn"]) if profile_cfg.get("yarn") is not None else None,
    )
    ac = arm_cfg(cfg, arm)
    blocks = resolve_blocks(cfg, profile, hole) if ac.get("fault") else ()
    cell_id = "%s/%s/%s/%s/%s" % (kind, profile_name, load, arm, hole)
    return Cell(
        id=cell_id,
        kind=kind,
        profile=profile_name,
        load=load,
        arm=arm,
        policy=str(ac.get("policy")),
        fault=bool(ac.get("fault")),
        hole=hole,
        blocks=blocks,
        description=str(ac.get("description", "")),
    )


def plan_cells(cfg: dict[str, Any]) -> list[Cell]:
    matrix = cfg.get("matrix")
    if not isinstance(matrix, dict):
        raise ValueError("config has no matrix")
    cells: list[Cell] = []
    kind = str(cfg.get("kind", ""))

    if "main" in matrix:
        main = matrix["main"]
        for profile_name in main["contexts"]:
            for load in main["loads"]:
                for arm in main["arms"]:
                    cells.append(make_cell(cfg, "main", profile_name, load, arm, str(main.get("hole", "mid"))))
    if "position" in matrix:
        pos = matrix["position"]
        for profile_name in pos["contexts"]:
            for hole in pos["holes"]:
                for arm in pos["arms"]:
                    cells.append(make_cell(cfg, "position", profile_name, str(pos["load"]), arm, hole))
    if "size" in matrix:
        size = matrix["size"]
        for profile_name in size["contexts"]:
            for hole in size["holes"]:
                for arm in size["arms"]:
                    cells.append(make_cell(cfg, "size", profile_name, str(size["load"]), arm, hole))
    if "multiregion" in matrix:
        mr = matrix["multiregion"]
        for profile_name in mr["contexts"]:
            for hole in mr["holes"]:
                for arm in mr["arms"]:
                    cells.append(make_cell(cfg, "multiregion", profile_name, str(mr["load"]), arm, hole))
    if "break_even" in matrix:
        be = matrix["break_even"]
        distances = (cfg.get("fault") or {}).get("tail_distances_tokens") or []
        for profile_name in be["contexts"]:
            for distance in distances:
                for arm in be["arms"]:
                    cells.append(make_cell(cfg, "break_even", profile_name, str(be["load"]), arm, "tail%d" % int(distance)))
    if not cells:
        raise ValueError("matrix produced no cells")
    # Stable order: group matched cells together.
    cells.sort(key=lambda c: (c.kind, c.profile, c.load, c.hole, c.arm))
    return cells


def select_cells(cells: list[Cell], matrix: str | None, limit: int | None) -> list[Cell]:
    if matrix and matrix != "all":
        wanted = {x.strip() for x in matrix.split(",") if x.strip()}
        cells = [c for c in cells if c.kind in wanted]
    if limit is not None:
        cells = cells[: max(0, int(limit))]
    return cells


def plan_summary(cfg: dict[str, Any], cells: list[Cell]) -> dict[str, Any]:
    measured = int(cfg["window"]["measured_windows"])
    warmup = int(cfg["window"]["warmup_windows"])
    by_kind: dict[str, int] = {}
    for cell in cells:
        by_kind[cell.kind] = by_kind.get(cell.kind, 0) + 1
    return {
        "name": cfg.get("name"),
        "kind": cfg.get("kind"),
        "cells": len(cells),
        "measured_windows": len(cells) * measured,
        "warmup_windows": len(cells) * warmup,
        "windows_per_cell": measured,
        "cells_by_kind": by_kind,
        "blocked_arms": [
            name for name, entry in (cfg.get("arms") or {}).items() if entry.get("blocked")
        ],
        "profiles": sorted({c.profile for c in cells}),
        "loads": sorted({c.load for c in cells}),
        "arms": sorted({c.arm for c in cells}),
    }


async def _run_window(
    backend,
    fault: FaultController,
    cfg: dict[str, Any],
    cell: Cell,
    window_index: int,
    warmup: bool,
) -> WindowRecord:
    events, trace_lock, prefix = make_schedule(cfg, cell, window_index)
    window_cfg = cfg["window"]
    scale = float(getattr(backend, "time_scale", 1.0) or 1.0)
    t0 = time.time_ns()
    t_x = float(window_cfg["t_x_s"])
    fault_lead = float(window_cfg["fault_lead_s"])
    apply_fault = bool(cell.fault and not warmup)
    fault_box: dict[str, Any] = {}
    fault_ready = asyncio.Event()
    if not apply_fault:
        fault_ready.set()

    async def arm_task() -> None:
        try:
            await asyncio.sleep(max(0.0, (t_x - fault_lead)) * scale)
            result = await fault.arm(cell.blocks, cell_id=cell.id, window=window_index,
                                     backend_kind=getattr(backend, "name", "unknown"))
            fault_box["result"] = result
        except Exception as exc:  # never deadlock X on a broken controller
            fault_box["error"] = "%s: %s" % (type(exc).__name__, exc)
        finally:
            fault_ready.set()

    async def launch(event, fault_task) -> RequestRecord:
        delay = max(0.0, event.at_s * scale - (time.time_ns() - t0) / 1e9)
        if delay:
            await asyncio.sleep(delay)
        if event.role == "X" and apply_fault:
            await fault_ready.wait()
            if fault_task is not None:
                try:
                    await fault_task
                except Exception:
                    pass
        return await backend.generate(
            event,
            profile=cell.profile,
            cell_id=cell.id,
            window=window_index,
            policy=cell.policy,
            fault=apply_fault,
        )

    task_handle = None
    if apply_fault:
        task_handle = asyncio.create_task(arm_task())
    jobs = [asyncio.create_task(launch(event, task_handle)) for event in events]
    try:
        records = await asyncio.gather(*jobs)
    finally:
        if task_handle is not None and not task_handle.done():
            task_handle.cancel()
    ended = time.time_ns()
    if apply_fault and task_handle is not None and not task_handle.done():
        try:
            await task_handle
        except Exception:
            pass
    if apply_fault:
        result = fault_box.get("result")
        fault_status = result.status if result is not None else "missing"
    else:
        fault_status = "none"
    return WindowRecord(
        cell_id=cell.id,
        kind=cell.kind,
        profile=cell.profile,
        load=cell.load,
        arm=cell.arm,
        policy=cell.policy,
        hole=cell.hole,
        window=window_index,
        warmup=warmup,
        trace_lock=trace_lock,
        scheduled_requests=len(events),
        arrival_span_s=float(window_cfg["arrival_span_s"]),
        started_ns=t0,
        ended_ns=ended,
        fault_status=fault_status,
        requests=records,
    )


async def run_cells(
    cfg: dict[str, Any],
    cells: list[Cell],
    out_dir: str,
    *,
    backend_kind: str | None = None,
    no_analyze: bool = False,
) -> dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    raw_dir = os.path.join(out_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    windows_path = os.path.join(raw_dir, "windows.jsonl")
    requests_path = os.path.join(raw_dir, "requests.jsonl")
    for path in (windows_path, requests_path):
        if os.path.exists(path):
            os.remove(path)

    cfg_view = json.loads(canonical_json(cfg))
    if backend_kind:
        cfg_view["backend"]["kind"] = backend_kind
    backend = make_backend(cfg_view, out_dir=out_dir)
    fault = MockFaultController(cfg_view, out_dir=out_dir) if backend.name == "mock" else FaultController(cfg_view, out_dir=out_dir)
    run_meta = {
        "started_ns": time.time_ns(),
        "config": {k: v for k, v in cfg_view.items() if not k.startswith("_")},
        "config_sha256": sha256_text(canonical_json(cfg_view)),
        "cells": [c.to_dict() for c in cells],
        "backend": backend.describe(),
        "fault": fault.describe(),
        "windows_per_cell": int(cfg["window"]["measured_windows"]),
        "warmup_windows": int(cfg["window"]["warmup_windows"]),
    }
    write_json(os.path.join(out_dir, "plan.json"), run_meta)
    write_json(os.path.join(out_dir, "run.json"), run_meta)

    try:
        for index, cell in enumerate(cells, 1):
            print("[%d/%d] %s" % (index, len(cells), cell.id), flush=True)
            await backend.start(policy=cell.policy, cell_id=cell.id)
            try:
                # Populate the external prefix once per cell. Prefixes are identical
                # across measured windows, so one population is sufficient.
                _, _, prefix = make_schedule(cfg_view, cell, 0)
                await backend.populate([prefix])
                total = int(cfg["window"]["warmup_windows"]) + int(cfg["window"]["measured_windows"])
                for w in range(total):
                    warmup = w < int(cfg["window"]["warmup_windows"])
                    measured_index = w - int(cfg["window"]["warmup_windows"])
                    record = await _run_window(backend, fault, cfg_view, cell, measured_index if not warmup else 0, warmup)
                    append_jsonl(windows_path, record.to_dict())
                    for req in record.requests:
                        row = req.to_dict()
                        row.update({
                            "cell_id": record.cell_id,
                            "kind": record.kind,
                            "profile": record.profile,
                            "load": record.load,
                            "arm": record.arm,
                            "policy": record.policy,
                            "hole": record.hole,
                            "window": record.window,
                            "warmup": record.warmup,
                            "trace_lock": record.trace_lock,
                            "fault_status": record.fault_status,
                        })
                        append_jsonl(requests_path, row)
                    if not warmup and record.fault_status not in ("none", "injected", "none"):
                        print("  [warn] window %d fault status=%s" % (record.window, record.fault_status), flush=True)
            finally:
                await backend.stop()
    finally:
        await backend.stop()

    run_meta["finished_ns"] = time.time_ns()
    write_json(os.path.join(out_dir, "run.json"), run_meta)
    if not no_analyze:
        from .analysis import analyze_run

        analyze_run(out_dir, cfg_view)
    return run_meta