"""vLLM AsyncLLM backend used for real measurements.

Requires the pinned vLLM/vLLM-Ascend environment and the Holemiss stack patches. The
engine is driven in-process (AsyncLLM), not through an HTTP detokenising server: this is
what makes per-token, client-side timestamps exact.

The engine-side fault fixture is part of the patched runtime. The runner publishes
arming records through FaultController; the runtime must consume them and make the
selected external GET fail. See docs/fault-injection.md.
"""

from __future__ import annotations

import os
import time
from typing import Any

from ..models import RequestPlan, RequestRecord
from ..schedule import BLOCK_SIZE
from .base import Backend, BackendError


class AsyncLLMBackend(Backend):
    name = "asyncllm"
    time_scale = 1.0

    def __init__(self, cfg: dict[str, Any], out_dir: str | None = None) -> None:
        super().__init__(cfg, out_dir)
        self.engine = None
        self._startup_s: float | None = None

    def _engine_args(self, policy: str = "recompute"):
        try:
            from vllm.config import LoggingConfig  # noqa: F401
            from vllm.config.kv_transfer import KVTransferConfig
            from vllm.engine.arg_utils import AsyncEngineArgs
        except Exception as exc:  # pragma: no cover - import guard
            raise BackendError(
                "the asyncllm backend needs vLLM installed in this Python environment: %s" % exc
            ) from exc
        cfg = self.cfg
        backend = cfg["backend"]
        model = str(backend.get("model") or os.environ.get("HOLEMISS_MODEL", ""))
        if not model:
            raise BackendError("set backend.model or HOLEMISS_MODEL")
        tp = int(backend.get("tensor_parallel_size", 8))
        kwargs: dict[str, Any] = {
            "model": model,
            "tokenizer": str(backend.get("tokenizer") or model),
            "tensor_parallel_size": tp,
            "max_model_len": int(backend.get("max_model_len", 131072)),
            "gpu_memory_utilization": float(backend.get("gpu_memory_utilization", 0.9)),
            "max_num_seqs": int(backend.get("max_num_seqs", 8)),
            "max_num_batched_tokens": int(backend.get("max_num_batched_tokens", 8192)),
            "async_scheduling": bool(backend.get("async_scheduling", True)),
            "disable_log_stats": False,
            "seed": 0,
        }
        connector = str(backend.get("kv_connector") or "AscendStoreConnector")
        extra = dict(backend.get("kv_connector_extra_config") or {})
        if connector.lower() not in ("none", "null", ""):
            extra.setdefault("backend", "mooncake")
            if bool(backend.get("load_async", True)):
                extra["load_async"] = True
            kwargs["kv_transfer_config"] = KVTransferConfig(
                kv_connector=connector,
                kv_role="kv_both",
                kv_connector_extra_config=extra,
                kv_load_failure_policy=policy,
            )
        layout = backend.get("layout")
        if layout:
            os.environ["VLLM_KV_CACHE_LAYOUT"] = str(layout)
        graph_mode = str(backend.get("graph_mode", "FULL")).upper()
        if graph_mode in ("FULL", "FULL_DECODE_ONLY", "FULL_AND_PIECEWISE"):
            kwargs["compilation_config"] = {
                "cudagraph_mode": graph_mode,
                "decode_cudagraph_capture_request_sizes": [1, 2, 4, 8],
                "prefill_cudagraph_capture_token_sizes": [8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192],
            }
        if backend.get("engine_args"):
            kwargs.update(dict(backend["engine_args"]))
        return AsyncEngineArgs(**kwargs)

    async def start(self, *, policy: str = "recompute", cell_id: str = "") -> None:
        import asyncio

        from vllm.v1.engine.async_llm import AsyncLLM

        args = self._engine_args(policy=policy)
        t0 = time.time()
        self.engine = await asyncio.get_running_loop().run_in_executor(
            None, lambda: AsyncLLM.from_engine_args(args)
        )
        self._startup_s = time.time() - t0

    async def stop(self) -> None:
        if self.engine is not None:
            try:
                await self.engine.shutdown()
            finally:
                self.engine = None

    async def populate(self, prefixes: list[list[int]]) -> None:
        # One short generation per unique prefix makes the external connector save the
        # prefix blocks. The patched stack has a quiet-period helper; we wait briefly.
        if self.engine is None:
            raise BackendError("engine is not started")
        from vllm import SamplingParams

        seen: set[tuple[int, ...]] = set()
        for prefix in prefixes:
            key = tuple(prefix[:64])  # dedupe on a prefix fingerprint
            if key in seen:
                continue
            seen.add(key)
            params = SamplingParams(temperature=0.0, max_tokens=1, ignore_eos=True, detokenize=False)
            rid = "populate-%d" % len(seen)
            async for _out in self.engine.generate({"prompt_token_ids": list(prefix)}, params, rid):
                pass

    async def generate(self, request: RequestPlan, *, profile: str, cell_id: str, window: int,
                       policy: str, fault: bool) -> RequestRecord:
        if self.engine is None:
            raise BackendError("engine is not started")
        from vllm import SamplingParams
        from vllm.sampling_params import RequestOutputKind

        params = SamplingParams(
            temperature=0.0,
            max_tokens=int(request.gen_tokens),
            ignore_eos=True,
            detokenize=False,
            output_kind=RequestOutputKind.DELTA,
        )
        # The policy is part of the connector identity; the engine must be started with
        # the matching kv_load_failure_policy for real runs. The per-request field is
        # retained in the record for audit.
        rec = RequestRecord(
            rid=request.rid,
            role=request.role,
            family=request.family,
            n_prompt=request.n_prompt,
            gen=request.gen_tokens,
            t_send_ns=time.time_ns(),
            chunks=[],
            token_ids=[],
            error=None,
            finish=None,
            fault_blocks=request.fault_blocks,
            backend=self.name,
            extra={"policy": policy, "fault": fault, "cell_id": cell_id, "window": window,
                   "profile": profile, "cached_prefix_blocks": request.n_prompt // BLOCK_SIZE},
        )
        try:
            async for out in self.engine.generate({"prompt_token_ids": list(request.prompt_token_ids)}, params, request.rid):
                ts = time.time_ns()
                output = out.outputs[0]
                if getattr(out, "num_cached_tokens", None) is not None:
                    rec.num_cached_tokens = int(out.num_cached_tokens)
                if output.token_ids:
                    rec.token_ids.extend(int(x) for x in output.token_ids)
                    rec.chunks.append((ts, len(output.token_ids)))
                if output.finish_reason:
                    rec.finish = str(output.finish_reason)
        except Exception as exc:  # keep the window and record the failure; never silently drop
            rec.error = "%s: %s" % (type(exc).__name__, exc)
        return rec