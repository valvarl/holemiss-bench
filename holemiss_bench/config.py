"""YAML configuration loader with ${ENV} expansion and validation."""

from __future__ import annotations

import copy
import os
from typing import Any

import yaml

from .utils import expand_env


REQUIRED = ("name", "kind", "backend", "window", "profiles", "slo", "loads")


class ConfigError(ValueError):
    pass


def load_config(path: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    if not os.path.exists(path):
        raise ConfigError("config not found: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    cfg = expand_env(raw)
    if overrides:
        cfg = deep_merge(cfg, overrides)
    validate(cfg, path)
    cfg["_config_path"] = os.path.abspath(path)
    return cfg


def deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def validate(cfg: dict[str, Any], path: str = "<config>") -> None:
    missing = [key for key in REQUIRED if key not in cfg]
    if missing:
        raise ConfigError("%s: missing top-level keys: %s" % (path, ", ".join(missing)))
    if not isinstance(cfg["profiles"], dict) or not cfg["profiles"]:
        raise ConfigError("%s: profiles must be a non-empty mapping" % path)
    for name, profile in cfg["profiles"].items():
        for key in ("context", "cached_prefix_tokens", "suffix_tokens", "gen_tokens"):
            if key not in profile:
                raise ConfigError("%s: profiles.%s missing %s" % (path, name, key))
        prefix = int(profile["cached_prefix_tokens"])
        if prefix <= 0 or prefix % 128:
            raise ConfigError("%s: profiles.%s cached_prefix_tokens must be positive and 128-aligned" % (path, name))
    if not isinstance(cfg["slo"], dict):
        raise ConfigError("%s: slo must be a mapping" % path)
    for profile in cfg["profiles"]:
        if profile not in cfg["slo"]:
            raise ConfigError("%s: no SLO thresholds for profile %s" % (path, profile))
    window = cfg["window"]
    for key in ("warmup_windows", "measured_windows", "arrival_span_s", "t_x_s", "fault_lead_s", "seed"):
        if key not in window:
            raise ConfigError("%s: window.%s is required" % (path, key))
    backend = cfg["backend"]
    if backend.get("kind", "asyncllm") not in ("asyncllm", "mock", "http"):
        raise ConfigError("%s: backend.kind must be asyncllm, mock or http" % path)


def profile(cfg: dict[str, Any], name: str) -> dict[str, Any]:
    try:
        return dict(cfg["profiles"][name])
    except KeyError as exc:
        raise ConfigError("unknown profile %r" % (name,)) from exc


def slo(cfg: dict[str, Any], profile_name: str) -> tuple[float, float]:
    entry = cfg["slo"][profile_name]
    return float(entry["ttft_ms"]), float(entry["tpot_ms"])


def backend_overrides(args) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if getattr(args, "backend", None):
        out.setdefault("backend", {})["kind"] = args.backend
    if getattr(args, "model", None):
        out.setdefault("backend", {})["model"] = args.model
        out.setdefault("backend", {})["tokenizer"] = args.model
    if getattr(args, "tp", None):
        out.setdefault("backend", {})["tensor_parallel_size"] = args.tp
    return out
