"""Data structures shared by the planner, runner, backends and analysis."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Profile:
    name: str
    context: str
    cached_prefix_tokens: int
    suffix_tokens: int
    gen_tokens: int
    max_model_len: int
    yarn: int | None = None


@dataclass(frozen=True)
class Cell:
    id: str
    kind: str
    profile: str
    load: str
    arm: str
    policy: str
    fault: bool
    hole: str
    blocks: tuple[int, ...]
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RequestPlan:
    rid: str
    role: str
    family: int
    prompt_token_ids: list[int]
    gen_tokens: int
    at_s: float
    fault_blocks: tuple[int, ...] = ()
    description: str = ""

    @property
    def n_prompt(self) -> int:
        return len(self.prompt_token_ids)


@dataclass
class RequestRecord:
    rid: str
    role: str
    family: int
    n_prompt: int
    gen: int
    t_send_ns: int
    chunks: list[tuple[int, int]]
    token_ids: list[int]
    error: str | None
    finish: str | None
    num_cached_tokens: int | None = None
    fault_blocks: tuple[int, ...] = ()
    backend: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["chunks"] = [[int(t), int(n)] for t, n in self.chunks]
        out["fault_blocks"] = list(self.fault_blocks)
        return out


@dataclass
class WindowRecord:
    cell_id: str
    kind: str
    profile: str
    load: str
    arm: str
    policy: str
    hole: str
    window: int
    warmup: bool
    trace_lock: str
    scheduled_requests: int
    arrival_span_s: float
    started_ns: int
    ended_ns: int
    fault_status: str | None
    requests: list[RequestRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["requests"] = [r.to_dict() for r in self.requests]
        return out