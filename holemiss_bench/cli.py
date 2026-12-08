"""Command line interface for the Holemiss benchmark."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

from . import __version__
from .analysis import analyze_run
from .config import ConfigError, backend_overrides, load_config
from .runner import plan_cells, plan_summary, run_cells, select_cells
from .utils import canonical_json, sha256_text, write_json


def _load(args) -> dict[str, Any]:
    overrides = backend_overrides(args)
    if getattr(args, "time_scale", None):
        overrides.setdefault("backend", {}).setdefault("mock", {})["time_scale"] = args.time_scale
    return load_config(args.config, overrides)


def _select_run_cells(cfg, args, limit):
    cells = select_cells(plan_cells(cfg), args.matrix, None)
    for field in ("profile", "load", "arm"):
        values = getattr(args, field, None)
        if values:
            cells = [cell for cell in cells if getattr(cell, field) in values]
    cells = select_cells(cells, None, limit)
    if not cells:
        raise SystemExit("no cells selected; check --matrix, --profile, --load, --arm and --limit")
    return cells


def cmd_plan(args) -> int:
    cfg = _load(args)
    cells = _select_run_cells(cfg, args, args.limit)
    summary = plan_summary(cfg, cells)
    if args.json:
        print(json.dumps({"summary": summary, "cells": [c.to_dict() for c in cells]}, indent=2))
    else:
        print("experiment: %s" % summary["name"])
        print("cells: %d; measured windows: %d; warmup windows: %d" % (
            summary["cells"], summary["measured_windows"], summary["warmup_windows"]))
        print("cells by kind: %s" % summary["cells_by_kind"])
        print("arms: %s; blocked: %s" % (summary["arms"], summary["blocked_arms"]))
        print("")
        for cell in cells:
            print("%-58s policy=%-8s fault=%-5s blocks=%s" % (
                cell.id, cell.policy, str(cell.fault), list(cell.blocks)))
    return 0


def cmd_run(args) -> int:
    cfg = _load(args)
    limit = args.limit
    if getattr(args, "quick", False) and limit is None:
        limit = 4
    cells = _select_run_cells(cfg, args, limit)
    out = os.path.abspath(args.out or cfg.get("output", {}).get("dir", "runs/out"))
    if args.check:
        from .backends import make_backend

        backend = make_backend(cfg, out_dir=out)
        print("config: %s" % cfg["_config_path"])
        print("backend: %s" % backend.describe())
        print("cells: %d; out: %s" % (len(cells), out))
        print("check: OK")
        return 0
    if args.dry_run:
        print(json.dumps({"cells": [c.to_dict() for c in cells], "out": out}, indent=2))
        return 0
    asyncio.run(run_cells(cfg, cells, out, backend_kind=args.backend, no_analyze=args.no_analyze))
    print("wrote %s" % out)
    return 0


def cmd_qualify(args) -> int:
    cfg = _load(args)
    out = os.path.abspath(args.out or cfg.get("output", {}).get("dir", "runs/exp2"))
    from .qualification import run_qualification

    asyncio.run(run_qualification(cfg, out, scenario_name=args.scenario, repeat=args.repeat,
                                  quick=args.quick, backend_kind=args.backend))
    print("wrote %s/qualification.json" % out)
    return 0


def cmd_figures(args) -> int:
    try:
        from .figures import generate

        manifest = generate(args.input, args.out)
    except ImportError as exc:
        print("error: figures require matplotlib, pandas and numpy: pip install 'holemiss-bench[plot]' (%s)" % exc, file=sys.stderr)
        return 2
    print(json.dumps(manifest["computed"], indent=2, sort_keys=True))
    print("wrote 6 figures to %s" % args.out)
    return 0


def cmd_analyze(args) -> int:
    summary = analyze_run(args.run_dir)
    print(json.dumps(summary["counts"], indent=2))
    print("summary: %s/summary.json" % args.run_dir)
    return 0


def cmd_doctor(args) -> int:
    print("holemiss-bench %s" % __version__)
    print("python: %s" % sys.version.split()[0])
    print("cwd: %s" % os.getcwd())
    try:
        import yaml  # noqa: F401
        print("pyyaml: OK")
    except Exception as exc:
        print("pyyaml: MISSING (%s)" % exc)
    cfg = _load(args) if args.config else None
    if cfg:
        print("config: %s" % cfg["_config_path"])
        print("profiles: %s" % ", ".join(sorted(cfg["profiles"])))
        print("backend: %s" % cfg["backend"].get("kind"))
    for extra, module in (("asyncllm", "vllm"), ("http", "httpx")):
        try:
            __import__(module)
            print("%s dependency: OK" % extra)
        except Exception:
            print("%s dependency: missing (optional)" % extra)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="holemiss-bench", description="Holemiss benchmark harness")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p):
        p.add_argument("--config", required=True, help="experiment YAML config")
        p.add_argument("--backend", choices=["mock", "asyncllm", "http"], default=None)
        p.add_argument("--model", default=None, help="override backend model/tokenizer")
        p.add_argument("--tp", type=int, default=None, help="override tensor parallel size")
        p.add_argument("--time-scale", type=float, default=None, help="mock scheduling scale")

    def add_slice_filters(p):
        p.add_argument("--profile", action="append", help="restrict to a profile key; repeat to select more")
        p.add_argument("--load", action="append", help="restrict to a load tier; repeat to select more")
        p.add_argument("--arm", action="append", help="restrict to an experiment arm; repeat to select more")

    p = sub.add_parser("plan", help="print the resolved cell plan")
    p.add_argument("experiment", nargs="?", help="optional experiment name (ignored; config identifies it)")
    add_common(p)
    p.add_argument("--matrix", default=None, help="comma-separated cell kinds (main,position,size,multiregion,break_even)")
    add_slice_filters(p)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("run", help="run a performance experiment")
    p.add_argument("experiment", nargs="?", help="optional experiment name (ignored; config identifies it)")
    add_common(p)
    p.add_argument("--out", default=None)
    p.add_argument("--matrix", default=None)
    add_slice_filters(p)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--quick", action="store_true", help="limit to the first four cells for a smoke")
    p.add_argument("--check", action="store_true", help="validate config/backend, do not run")
    p.add_argument("--dry-run", action="store_true", help="print cells, do not start a backend")
    p.add_argument("--no-analyze", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("qualify", help="run Experiment 2 qualification scenarios")
    p.add_argument("experiment", nargs="?", help="optional experiment name (ignored; config identifies it)")
    add_common(p)
    p.add_argument("--out", default=None)
    p.add_argument("--scenario", default=None)
    p.add_argument("--repeat", type=int, default=None)
    p.add_argument("--quick", action="store_true")
    p.set_defaults(func=cmd_qualify)

    p = sub.add_parser("figures", help="generate the six Ascend RFC Experiment-1 figures")
    p.add_argument("--input", required=True, help="benchmark run directory or frozen canonical dataset")
    p.add_argument("--out", required=True, help="output directory for PNGs and figures.json")
    p.set_defaults(func=cmd_figures)

    p = sub.add_parser("analyze", help="summarise a finished run directory")
    p.add_argument("run_dir")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("doctor", help="check local dependencies and a config")
    p.add_argument("--config", default=None)
    p.set_defaults(func=cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ConfigError, FileNotFoundError, ValueError, KeyError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())