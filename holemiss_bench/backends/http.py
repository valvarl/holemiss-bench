"""OpenAI-compatible HTTP backend (portable smoke/integration path).

This backend does not inject faults: use it with the mock or with a server whose
fault-injection control plane is implemented separately. It requires httpx.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..models import RequestPlan, RequestRecord
from .base import Backend, BackendError


class HTTPBackend(Backend):
    name = "http"
    time_scale = 1.0

    def __init__(self, cfg: dict[str, Any], out_dir: str | None = None) -> None:
        super().__init__(cfg, out_dir)
        self.endpoint = str(cfg["backend"].get("endpoint") or "http://127.0.0.1:8000")
        self.model = str(cfg["backend"].get("model") or "")
        self._client = None

    async def start(self, *, policy: str = "recompute", cell_id: str = "") -> None:
        try:
            import httpx
        except Exception as exc:  # pragma: no cover
            raise BackendError("http backend requires httpx: pip install 'holemiss-bench[http]'") from exc
        self._client = httpx.AsyncClient(base_url=self.endpoint, timeout=None)

    async def stop(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def populate(self, prefixes: list[list[int]]) -> None:
        return None

    async def generate(self, request: RequestPlan, *, profile: str, cell_id: str, window: int,
                       policy: str, fault: bool) -> RequestRecord:
        if fault:
            raise BackendError("http backend cannot inject a failed GET; use asyncllm with the Holemiss runtime")
        if self._client is None:
            raise BackendError("http backend is not started")
        t_send = time.time_ns()
        chunks: list[tuple[int, int]] = []
        token_ids: list[int] = []
        finish = None
        error = None
        payload = {
            "model": self.model,
            "prompt": list(request.prompt_token_ids),
            "max_tokens": int(request.gen_tokens),
            "temperature": 0.0,
            "stream": True,
            "ignore_eos": True,
        }
        try:
            async with self._client.stream("POST", "/v1/completions", json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except ValueError:
                        continue
                    choice = (obj.get("choices") or [{}])[0]
                    toks = choice.get("token_ids") or []
                    if toks:
                        token_ids.extend(int(x) for x in toks)
                        chunks.append((time.time_ns(), len(toks)))
                    if choice.get("finish_reason"):
                        finish = str(choice["finish_reason"])
        except Exception as exc:
            error = "%s: %s" % (type(exc).__name__, exc)
        return RequestRecord(
            rid=request.rid,
            role=request.role,
            family=request.family,
            n_prompt=request.n_prompt,
            gen=request.gen_tokens,
            t_send_ns=t_send,
            chunks=chunks,
            token_ids=token_ids,
            error=error,
            finish=finish,
            fault_blocks=request.fault_blocks,
            backend=self.name,
        )