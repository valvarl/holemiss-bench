"""Deterministic frozen-trace generator.

The campaign trace is an open-loop schedule: a Poisson stream of healthy background
requests plus four fixed requests. The same schedule (request ids, arrival offsets,
prompt hashes and hole geometry) is replayed for every arm of a matched cell; only the
policy/fault settings differ.

Token ids here are deterministic synthetic ids. On the measured stack the same prompt
bytes were loaded from a frozen corpus; the benchmark cares about lengths, block
alignment and cache identity, not the particular vocabulary values.
"""

from __future__ import annotations

import hashlib
import random
from typing import Any

from .config import profile as get_profile
from .models import Cell, Profile, RequestPlan
from .utils import canonical_json, stable_hash


BLOCK_SIZE = 128


def block_count(profile: Profile) -> int:
    return profile.cached_prefix_tokens // BLOCK_SIZE


def resolve_blocks(cfg: dict[str, Any], profile: Profile, hole: str) -> tuple[int, ...]:
    """Return the logical 128-token prefix blocks that fail for this hole."""
    fault = cfg.get("fault", {})
    block_size = int(fault.get("block_size_tokens", BLOCK_SIZE))
    if block_size != BLOCK_SIZE:
        raise ValueError("this benchmark only supports 128-token logical blocks")
    nblocks = profile.cached_prefix_tokens // block_size

    if hole.startswith("tail"):
        distance = int(hole[4:])
        if distance <= 0 or distance % block_size:
            raise ValueError("tail distance must be a positive multiple of 128: %s" % hole)
        block = (profile.cached_prefix_tokens - distance) // block_size
        return (max(0, min(block, nblocks - 1)),)
    if hole == "disjoint":
        return (max(0, nblocks // 4), max(0, (3 * nblocks) // 4))

    per_profile = (fault.get("holes") or {}).get(profile.name) or {}
    if hole not in per_profile:
        raise KeyError("no hole %r for profile %s (configure fault.holes.%s)" % (hole, profile.name, profile.name))
    blocks = tuple(int(x) for x in per_profile[hole])
    for block in blocks:
        if not 0 <= block < nblocks:
            raise ValueError("hole block %d outside %s prefix (%d blocks)" % (block, profile.name, nblocks))
    return blocks


def _tokens(rng: random.Random, n: int) -> list[int]:
    return [rng.randint(1, 32_000) for _ in range(n)]


def _suffix(rng: random.Random, n: int) -> list[int]:
    return [rng.randint(1, 32_000) for _ in range(n)]


def make_schedule(cfg: dict[str, Any], cell: Cell, window_index: int) -> tuple[list[RequestPlan], str, list[int]]:
    """Build one window schedule.

    Returns (requests, trace_lock, base_prefix). The trace lock is arm-independent: it
    describes request ids, roles, families, arrival offsets, prompt hashes and lengths.
    """
    prof_cfg = get_profile(cfg, cell.profile)
    prof = Profile(
        name=cell.profile,
        context=str(prof_cfg["context"]),
        cached_prefix_tokens=int(prof_cfg["cached_prefix_tokens"]),
        suffix_tokens=int(prof_cfg["suffix_tokens"]),
        gen_tokens=int(prof_cfg["gen_tokens"]),
        max_model_len=int(prof_cfg.get("max_model_len", 131072)),
        yarn=int(prof_cfg["yarn"]) if prof_cfg.get("yarn") is not None else None,
    )
    window = cfg["window"]
    seed = int(stable_hash(window["seed"], cell.profile, cell.load, cell.hole, window_index) & 0xFFFFFFFF)
    rng = random.Random(seed)

    prefix_rng = random.Random(int(stable_hash(window["seed"], "prefix", cell.profile, cell.hole) & 0xFFFFFFFF))
    prefix = _tokens(prefix_rng, prof.cached_prefix_tokens)
    suffix_len = int(prof.suffix_tokens)
    gen = int(prof.gen_tokens)

    anchors = cfg.get("anchors", {})
    decode = anchors.get("decode", {})
    prefill = anchors.get("prefill", {})
    t_x = float(window["t_x_s"])
    decode_count = int(decode.get("count", 2))
    decode_gen = int(decode.get("gen_tokens", 256))
    decode_lead = float(decode.get("lead_s", 10.0))
    prefill_len = int(prefill.get("uncached_tokens", 2048))
    prefill_lead = float(prefill.get("lead_s", 0.0))
    arrival_span = float(window["arrival_span_s"])

    events: list[RequestPlan] = []
    used: set[str] = set()

    def add(rid: str, role: str, family: int, prompt: list[int], gen_tokens: int, at_s: float,
            fault_blocks: tuple[int, ...] = (), description: str = "") -> None:
        if rid in used:
            raise ValueError("duplicate rid %s" % rid)
        used.add(rid)
        events.append(RequestPlan(rid, role, family, prompt, gen_tokens, at_s, fault_blocks, description))

    # Background healthy Poisson arrivals over [0, arrival_span).
    rps = float(cfg["loads"][cell.load]["rps"])
    t = 0.0
    background = 0
    while True:
        t += rng.expovariate(rps) if rps > 0 else arrival_span
        if t >= arrival_span:
            break
        rid = "w%02dH%d" % (window_index, background)
        prompt = prefix + _suffix(rng, suffix_len)
        add(rid, "H", background % 3, prompt, gen, t, description="background")
        background += 1

    # D0/D1 long decode anchors, scheduled decode_lead seconds before X.
    for i in range(decode_count):
        rid = "w%02dD%d" % (window_index, i)
        prompt = prefix + _suffix(rng, suffix_len)
        add(rid, "D", i, prompt, decode_gen, t_x - decode_lead,
            description="decode anchor")

    # P: uncached prefill control at the same planned instant as X.
    if prefill_len > 0:
        prompt = _tokens(rng, prefill_len)
        add("w%02dP" % window_index, "P", 0, prompt, gen, t_x + prefill_lead,
            description="uncached prefill anchor")

    # X: the focal request; its prompt contains the full prefix and a unique suffix.
    prompt_x = prefix + _suffix(rng, suffix_len)
    fault_blocks = cell.blocks if cell.fault else ()
    add("w%02dX" % window_index, "X", 0, prompt_x, gen, t_x,
        fault_blocks=fault_blocks, description="focal request")

    events.sort(key=lambda e: (e.at_s, e.rid))
    lock_events = []
    for event in events:
        prompt_hash = hashlib.sha256("".join(str(x) for x in event.prompt_token_ids).encode()).hexdigest()[:16]
        lock_events.append({
            "rid": event.rid,
            "role": event.role,
            "family": event.family,
            "t": round(event.at_s, 9),
            "gen": event.gen_tokens,
            "n_prompt": event.n_prompt,
            "sha16": prompt_hash,
        })
    trace_lock = hashlib.sha256(canonical_json(lock_events).encode("utf-8")).hexdigest()
    return events, trace_lock, prefix


def schedule_identity(events: list[RequestPlan]) -> str:
    """Arm-independent identity of a schedule for the trace-lock check."""
    items = [(e.rid, e.role, e.family, round(e.at_s, 9), e.gen_tokens, e.n_prompt) for e in events]
    return hashlib.sha256(canonical_json(items).encode("utf-8")).hexdigest()