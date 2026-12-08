"""Backend adapters."""

from __future__ import annotations

from typing import Any

from .base import Backend


def make_backend(cfg: dict[str, Any], out_dir: str | None = None) -> Backend:
    kind = str(cfg.get("backend", {}).get("kind", "asyncllm")).lower()
    if kind == "mock":
        from .mock import MockBackend

        return MockBackend(cfg, out_dir=out_dir)
    if kind == "asyncllm":
        from .asyncllm import AsyncLLMBackend

        return AsyncLLMBackend(cfg, out_dir=out_dir)
    if kind == "http":
        from .http import HTTPBackend

        return HTTPBackend(cfg, out_dir=out_dir)
    raise ValueError("unknown backend %r" % kind)


__all__ = ["Backend", "make_backend"]
