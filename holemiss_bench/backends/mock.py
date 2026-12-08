"""CPU-only mocked backend.

It produces deterministic, plausible token traces so the trace, SLO, cohort and
analysis code can be tested without an NPU. It is NOT evidence: the numbers are
synthetic. Use it for CI and onboarding only.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from ..models import RequestPlan, RequestRecord
from ..utils import stable_hash
from .base import Backend


class MockBackend(Backend):
    name = "mock"

    def __init__(self, cfg: dict[str, Any], out_dir: str | None = None) -> None:
        super().__init__(cfg, out_dir)
        mock = (cfg.get("backend", {}).get("mock") or {})
        self.time_scale = float(mock.get("time_scale", 0.001))
        self.ttft_base_ms = float(mock.get("ttft_base_ms", 1200.0))
        self.tpot_ms = float(mock.get("tpot_ms", 110.0))
        self.recompute_extra_ms = float(mock.get("recompute_extra_ms", 12000.0))
        self.repair_extra_ms = float(mock.get("repair_extra_ms", 900.0))

    async def start(self, *, policy: str = "recompute", cell_id: str = "") -> None:
        return None

    async def stop(self) -> None:
        return None

    async def populate(self, prefixes: list[list[int]]) -> None:
        # Simulated store: the mock has no external cache; just validate inputs.
        if any(not p for p in prefixes):
            raise ValueError("empty prefix in populate")
        return None

    async def generate(self, request: RequestPlan, *, profile: str, cell_id: str, window: int,
                       policy: str, fault: bool) -> RequestRecord:
        seed = stable_hash(cell_id, window, request.rid, policy, fault)
        jitter = (seed % 1000) / 1000.0 * 80.0
        ttft = self.ttft_base_ms + jitter
        # Recompute is expensive for long prefixes; repair pays a bounded recovery.
        prefix_blocks = max(1, request.n_prompt // 128)
        if fault and policy == "recompute":
            ttft += self.recompute_extra_ms * min(1.0, prefix_blocks / 512.0)
        elif fault and policy == "repair":
            ttft += self.repair_extra_ms
        n = int(request.gen_tokens)
        t_send = time.time_ns()
        t_first = t_send + int(ttft * 1e6)
        chunks = []
        for i in range(n):
            chunks.append((t_first + int(i * self.tpot_ms * 1e6), 1))
        # Simulated compute time (scaled so a mock smoke is seconds, not minutes).
        await asyncio.sleep(max(0.0, (ttft + n * self.tpot_ms) / 1000.0 * self.time_scale))
        finish = "length"
        return RequestRecord(
            rid=request.rid,
            role=request.role,
            family=request.family,
            n_prompt=request.n_prompt,
            gen=request.gen_tokens,
            t_send_ns=t_send,
            chunks=chunks,
            token_ids=list(range(n)),
            error=None,
            finish=finish,
            num_cached_tokens=request.n_prompt,
            fault_blocks=request.fault_blocks,
            backend=self.name,
            extra={"mock": True, "policy": policy, "fault": fault},
        )