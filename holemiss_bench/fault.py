"""Fault-injection contract.

The benchmark runner does not reach into the connector/worker. It only publishes an
arming record that the Holemiss runtime fixture consumes before X is submitted:

    <fault_dir>/arm-<seq>.json   {"cells": [block ids], ...}
    <fault_dir>/ack-<seq>.json   {"status": "injected"|"failed"|"refused"|"ambiguous", ...}

The default reference fixture in the patched stack watches a directory; config field
backend.fault.kind selects the transport. With kind=none the controller is a no-op and
the cell must be a healthy arm. A missing ack is reported as "timeout" and the window is
marked invalid; it is never silently treated as a successful fault.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any

from .utils import write_json


@dataclass
class FaultResult:
    status: str
    armed_ns: int
    acked_ns: int | None = None
    cells: tuple[int, ...] = ()
    detail: dict[str, Any] = field(default_factory=dict)


class FaultController:
    def __init__(self, cfg: dict[str, Any], out_dir: str | None = None) -> None:
        self.cfg = cfg
        backend = cfg.get("backend", {})
        self.kind = str((backend.get("fault") or {}).get("kind", "none"))
        self.directory = str((backend.get("fault") or {}).get("directory") or "")
        self.ack_timeout_s = float((backend.get("fault") or {}).get("ack_timeout_s", 30))
        self.out_dir = out_dir or ".holemiss/faults"
        self._seq = 0

    @property
    def enabled(self) -> bool:
        return self.kind not in ("none", "", None)

    def describe(self) -> dict[str, Any]:
        return {"kind": self.kind, "directory": self.directory, "ack_timeout_s": self.ack_timeout_s}

    async def arm(self, blocks: tuple[int, ...], *, cell_id: str, window: int, backend_kind: str) -> FaultResult:
        if not self.enabled:
            return FaultResult("none", time.time_ns(), cells=tuple(blocks))
        if not blocks:
            return FaultResult("none", time.time_ns(), cells=())
        self._seq += 1
        seq = self._seq
        armed = time.time_ns()
        directory = self.directory or self.out_dir
        os.makedirs(directory, exist_ok=True)
        spec = {
            "seq": seq,
            "cell_id": cell_id,
            "window": window,
            "blocks": list(blocks),
            "backend": backend_kind,
            "armed_ns": armed,
            "kind": "failed_get",
        }
        write_json(os.path.join(directory, "arm-%04d.json" % seq), spec)
        deadline = time.monotonic() + self.ack_timeout_s
        ack_path = os.path.join(directory, "ack-%04d.json" % seq)
        while time.monotonic() < deadline:
            if os.path.exists(ack_path):
                try:
                    with open(ack_path, "r", encoding="utf-8") as fh:
                        ack = json.load(fh)
                except (OSError, ValueError) as exc:
                    return FaultResult("failed", armed, detail={"error": str(exc)})
                return FaultResult(str(ack.get("status", "injected")), armed, time.time_ns(), tuple(blocks), ack)
            await asyncio.sleep(0.005)
        return FaultResult("timeout", armed, cells=tuple(blocks), detail={"ack": ack_path})

    def reset(self) -> None:
        self._seq = 0


class MockFaultController(FaultController):
    """No-op controller for the mock backend."""

    def __init__(self, cfg: dict[str, Any], out_dir: str | None = None) -> None:
        super().__init__(cfg, out_dir)
        self.kind = "none"
