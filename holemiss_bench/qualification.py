"""Experiment 2 — qualification scenarios.

This is deliberately separate from the performance campaign. It asks whether a failed
external read is reported/certified/fallback-ed correctly and whether the returned token
ids match a clean reference. The real store/transport and writer-lifetime checks need the
patched runtime; the harness records them as scenario outcomes and evidence fields.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from .backends import make_backend
from .config import profile as get_profile
from .fault import FaultController, MockFaultController
from .models import Profile, RequestPlan, RequestRecord
from .schedule import resolve_blocks
from .utils import write_json


def _profile(cfg: dict[str, Any], name: str) -> Profile:
    p = get_profile(cfg, name)
    return Profile(
        name=name,
        context=str(p["context"]),
        cached_prefix_tokens=int(p["cached_prefix_tokens"]),
        suffix_tokens=int(p["suffix_tokens"]),
        gen_tokens=int(p["gen_tokens"]),
        max_model_len=int(p.get("max_model_len", 32768)),
        yarn=int(p["yarn"]) if p.get("yarn") is not None else None,
    )


def _scenario_config(cfg: dict[str, Any], scenario: dict[str, Any]) -> tuple[Profile, dict[str, Any], tuple[int, ...]]:
    profile_name = next(iter(cfg["profiles"]))
    prof = _profile(cfg, profile_name)
    fault = bool(scenario.get("fault"))
    hole = str(scenario.get("hole") or (cfg.get("fault") or {}).get("default_hole", "mid"))
    blocks = resolve_blocks(cfg, prof, hole) if fault else ()
    return prof, {"name": scenario["name"], "fault": fault, "expected": scenario.get("expect", "")}, blocks


def _prompt(prof: Profile, index: int) -> RequestPlan:
    prefix = [((i * 7919 + 13) % 32000) + 1 for i in range(prof.cached_prefix_tokens)]
    suffix = [((i * 104729 + index * 37 + 7) % 32000) + 1 for i in range(prof.suffix_tokens)]
    return RequestPlan(
        rid="qual-%05d-X" % index,
        role="X",
        family=0,
        prompt_token_ids=prefix + suffix,
        gen_tokens=prof.gen_tokens,
        at_s=0.0,
        fault_blocks=(),
    )


async def run_qualification(cfg: dict[str, Any], out_dir: str, *, scenario_name: str | None = None,
                            repeat: int | None = None, quick: bool = False,
                            backend_kind: str | None = None) -> dict[str, Any]:
    qualification = cfg.get("qualification") or {}
    scenarios = list(qualification.get("scenarios") or [])
    if not scenarios:
        raise ValueError("config has no qualification.scenarios")
    if scenario_name:
        scenarios = [s for s in scenarios if s.get("name") == scenario_name]
        if not scenarios:
            raise ValueError("unknown scenario %r" % scenario_name)
    n = int(repeat if repeat is not None else qualification.get("requests_per_scenario", 500))
    if quick:
        n = min(n, 3)
    cfg = {**cfg, "backend": dict(cfg["backend"])}
    if backend_kind:
        cfg["backend"]["kind"] = backend_kind
    backend = make_backend(cfg, out_dir=out_dir)
    fault = MockFaultController(cfg, out_dir=out_dir) if backend.name == "mock" else FaultController(cfg, out_dir=out_dir)
    scenario_rows = []
    reference: dict[str, list[int]] = {}
    try:
        for scenario in scenarios:
            prof, info, blocks = _scenario_config(cfg, scenario)
            policy = str(scenario.get("policy", "repair"))
            await backend.start(policy=policy, cell_id=info["name"])
            try:
                await backend.populate([_prompt(prof, 0).prompt_token_ids[: prof.cached_prefix_tokens]])
                rows = []
                for i in range(n):
                    req = _prompt(prof, i)
                    req = RequestPlan(req.rid, req.role, req.family, req.prompt_token_ids, req.gen_tokens, 0.0, blocks if info["fault"] else ())
                    if info["fault"]:
                        await fault.arm(blocks, cell_id=info["name"], window=0, backend_kind=backend.name)
                    rec = await backend.generate(req, profile=prof.name, cell_id=info["name"], window=0,
                                                 policy=policy, fault=info["fault"])
                    rows.append(rec)
                scenario_rows.append({
                    "scenario": info["name"],
                    "fault": info["fault"],
                    "expected": info["expected"],
                    "requests": n,
                    "completed": sum(1 for r in rows if r.error is None and r.token_ids),
                    "errors": sum(1 for r in rows if r.error),
                    "token_ids": [r.token_ids for r in rows],
                    "chunks": [r.chunks for r in rows],
                    "fault_status": fault.describe(),
                    "evidence_fields": list(qualification.get("evidence_fields") or []),
                    "evidence": [r.extra.get("evidence") for r in rows if r.extra.get("evidence")],
                })
                if info["name"] == "clean_read" or not reference:
                    reference = {str(i): rows[i].token_ids for i in range(len(rows))}
                elif qualification.get("token_equivalence", {}).get("enabled", True):
                    equal = 0
                    for i, rec in enumerate(rows):
                        if rec.token_ids and rec.token_ids == reference.get(str(i)):
                            equal += 1
                    scenario_rows[-1]["token_equal_to_clean"] = equal
                    scenario_rows[-1]["token_equivalence_required"] = n
            finally:
                await backend.stop()
    finally:
        await backend.stop()

    result = {
        "kind": "exp2-qualification",
        "started_ns": time.time_ns(),
        "scenarios": scenario_rows,
        "repeat": n,
        "note": "Token-equality and writer-lifetime results must be judged with the evidence fields; "
                "the mock backend cannot qualify a real store/transport.",
    }
    write_json(out_dir + "/qualification.json", result)
    return result