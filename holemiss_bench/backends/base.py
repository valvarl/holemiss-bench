"""Backend interface.

A backend owns the model/server process for one cell. It receives a RequestPlan and
returns a RequestRecord with client-observed token timestamps. The trace generator and
the SLO/metric code are independent of the backend.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..models import RequestPlan, RequestRecord


class BackendError(RuntimeError):
    pass


class Backend(ABC):
    name = "base"
    time_scale = 1.0

    def __init__(self, cfg: dict[str, Any], out_dir: str | None = None) -> None:
        self.cfg = cfg
        self.out_dir = out_dir

    @abstractmethod
    async def start(self, *, policy: str = "recompute", cell_id: str = "") -> None:
        """Start the engine/server for one cell."""

    @abstractmethod
    async def stop(self) -> None:
        """Stop the engine/server."""

    @abstractmethod
    async def populate(self, prefixes: list[list[int]]) -> None:
        """Make the external KV prefixes available for lookup."""

    @abstractmethod
    async def generate(self, request: RequestPlan, *, profile: str, cell_id: str, window: int,
                       policy: str, fault: bool) -> RequestRecord:
        """Run one request and return its observed token timestamps."""

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "time_scale": self.time_scale}