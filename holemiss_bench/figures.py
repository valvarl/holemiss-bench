"""Generate the six Ascend RFC Experiment-1 figures from a run or frozen dataset.

The command is:

    holemiss-bench figures --input <run-or-dataset> --out <dir>

Data is read through holemiss_bench.canonical. Nothing in this module contains
the published measurements; all values come from the input records.
"""

from __future__ import annotations

import json
import os
from typing import Any

from .canonical import Dataset, load_dataset
from .utils import p50

MaxNLocator = None
MultipleLocator = None

CONTEXT_ORDER = ["16K", "32K", "64K", "128K"]
LOAD_ORDER = [("low", 0.075), ("moderate", 0.15), ("high", 0.225)]
POLICIES = [
    ("R", "Recompute", "tab:orange", "s", "--"),
    ("HR", "Holemiss repair", "tab:blue", "o", "-"),
]
NO_FAULT = ("H2", "No fault (repair enabled)", "0.30", "D", ":")
FIGURES = [
    "ascend-exp1-ttft.png",
    "ascend-exp1-slo-goodput.png",
    "ascend-exp1-position.png",
    "ascend-exp1-sensitivity.png",
    "ascend-exp1-itl.png",
    "ascend-exp1-decode-timing.png",
]


def generate(input_path: str, out_dir: str) -> dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    global MaxNLocator, MultipleLocator
    from matplotlib.ticker import MaxNLocator as _MaxNLocator, MultipleLocator as _MultipleLocator
    MaxNLocator, MultipleLocator = _MaxNLocator, _MultipleLocator

    ds = load_dataset(input_path)
    os.makedirs(out_dir, exist_ok=True)
    contexts = [ctx for ctx in CONTEXT_ORDER if ctx in set(ds.summary.ctx)]
    loads = [(load, rate) for load, rate in LOAD_ORDER if load in set(ds.summary.load)]
    if not contexts:
        raise ValueError("dataset has no known contexts")
    if not loads:
        raise ValueError("dataset has no known loads")
    main = ds.summary[ds.summary.block == "main"]

    _configure(plt)
    outputs = {}
    outputs[FIGURES[0]] = _make_ttft(plt, np, main, contexts, loads, out_dir)
    outputs[FIGURES[1]] = _make_slo(plt, np, main, contexts, loads, out_dir)
    outputs[FIGURES[2]] = _make_position(plt, np, main, ds.summary, contexts, out_dir)
    outputs[FIGURES[3]] = _make_geometry(plt, np, main, ds.summary, contexts, out_dir)
    outputs[FIGURES[4]] = _make_itl(plt, np, ds.itl, contexts, loads, out_dir)
    outputs[FIGURES[5]] = _make_decode(plt, np, ds.decode, contexts, loads, out_dir)

    computed = {"cells": int(len(ds.summary)), "windows": int(len(ds.data)),
                "itl_cells": int(len(ds.itl)), "decode_windows": int(len(ds.decode))}
    q = ds.summary[(ds.summary.ctx == "128K") & (ds.summary.load == "high")
                   & (ds.summary.block == "main") & ds.summary.arm.isin(["R", "HR"])]
    if len(q):
        computed["128k_high"] = {
            str(row.arm): {
                "x_ttft_ms_p50": float(row.ttft_p50),
                "slo": float(row.slo),
                "goodput_b_rps": float(row.goodput_b),
            }
            for row in q.itertuples()
        }
    iq = ds.itl[(ds.itl.ctx == "128K") & (ds.itl.load == "high") & ds.itl.arm.isin(["R", "HR"])] if len(ds.itl) else ds.itl
    if len(iq):
        computed["128k_high_itl"] = {
            str(row.arm): {"p99_ms": float(row.p99_ms), "max_ms": float(row.max_ms),
                           "gaps_gt_250ms": int(row.gaps_gt_250ms), "n_gaps": int(row.n_gaps)}
            for row in iq.itertuples()
        }
    dq = ds.decode[(ds.decode.ctx == "128K") & (ds.decode.load == "high") & ds.decode.arm.isin(["R", "HR"])] if len(ds.decode) else ds.decode
    if len(dq):
        for arm in ("R", "HR"):
            sub = dq[dq.arm == arm]
            if len(sub):
                computed.setdefault("128k_high_decode", {})[arm] = {
                    "windows": int(len(sub)), "itl_p95_ms_median": float(sub.itl_p95_ms.median()),
                    "itl_max_ms_median": float(sub.itl_max_ms.median()),
                }
    manifest = {"input": os.path.abspath(input_path), "out": os.path.abspath(out_dir),
                "source": ds.manifest, "computed": computed, "figures": sorted(outputs)}
    with open(os.path.join(out_dir, "figures.json"), "w") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return manifest


def _configure(plt) -> None:
    plt.style.use("default")
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "font.weight": "normal",
        "axes.titleweight": "normal",
        "figure.titleweight": "normal",
    })


def _header(plt, fig, title, subtitle, horizontal_reference=False):
    from matplotlib.lines import Line2D

    fig.suptitle(title, y=0.972, fontsize=16)
    fig.text(0.5, 0.905, subtitle, ha="center", va="top", fontsize=11)
    handles = [
        Line2D([], [], color=color, marker=None if horizontal_reference and arm == "H2" else marker,
               linestyle=style, markerfacecolor=color if arm == "HR" else "none", label=label)
        for arm, label, color, marker, style in [*POLICIES, NO_FAULT]
    ]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.864),
               ncols=3, frameon=False)


def _style_axis(ax) -> None:
    ax.grid(axis="y", alpha=0.35)
    ax.set_axisbelow(True)


def _plot_series(np, ax, points, metric, scale=1, spread=False, x_values=None, include_no_fault=False):
    labels = list(points)
    x = np.arange(len(labels)) if x_values is None else np.asarray(x_values)
    series = [NO_FAULT, *POLICIES] if include_no_fault else POLICIES
    for arm, _, color, marker, style in series:
        rows = [points[key].loc[arm] if arm in points[key].index else None for key in labels]
        if all(row is None for row in rows):
            continue
        y = np.array([row[metric] if row is not None else np.nan for row in rows]) / scale
        if spread:
            low = np.array([row.ttft_min if row is not None else np.nan for row in rows]) / scale
            high = np.array([row.ttft_max if row is not None else np.nan for row in rows]) / scale
            ax.errorbar(x, y, yerr=(y - low, high - y), fmt="none", ecolor=color,
                        alpha=0.45, elinewidth=1, capsize=3)
        ax.plot(x, y, color=color, marker=marker, linestyle=style, lw=1.6,
                markersize={"H2": 10, "R": 7, "HR": 4.5}[arm],
                markerfacecolor=color if arm == "HR" else "none",
                zorder=4 if arm == "HR" else 3)
    ax.set_xticks(x, labels)


def _no_fault_reference(np, ax, summary, ctx, label_x=0.5):
    row = summary[(summary.ctx == ctx) & (summary.load == "moderate") & (summary.arm == "H2")]
    if not len(row):
        return None
    median_s = float(row.ttft_p50.iloc[0]) / 1000
    _, _, color, _, style = NO_FAULT
    ax.axhline(median_s, color=color, linestyle=style, lw=1.6)
    ax.annotate("%.2f s" % median_s, (label_x, median_s), xycoords=ax.get_yaxis_transform(),
                xytext=(0, 3), textcoords="offset points", ha="center", va="bottom",
                color=color, fontsize=9)
    return median_s


def _add_value_rows(np, ax, points, metric, scale, decimals, labels, shared_control=False):
    rows = [(name, color, (arm,)) for arm, name, color, _, _ in [*POLICIES, NO_FAULT]]
    if shared_control:
        rows = [rows[0], ("Repair / no fault", "0.25", ("HR", "H2"))]
    for row, (name, color, arms) in enumerate(rows):
        offset = -24 - 12 * row
        if not any(arm in values.index for values in points.values() for arm in arms):
            continue
        for x, values in enumerate(points.values()):
            formatted = [f"{values.loc[arm, metric] / scale:.{decimals}f}"
                         for arm in arms if arm in values.index]
            if not formatted:
                continue
            value = " / ".join(dict.fromkeys(formatted))
            ax.annotate(value, (x, 0), xycoords=ax.get_xaxis_transform(),
                        xytext=(0, offset), textcoords="offset points", ha="center", va="top",
                        fontsize=9, color=color, annotation_clip=False)
        if labels:
            present = tuple(arm for arm in arms if any(arm in values.index for values in points.values()))
            name = {("HR",): "Repair", ("H2",): "No fault"}.get(present, name)
            ax.annotate(name, (0, 0), xycoords="axes fraction", xytext=(-3, offset),
                        textcoords="offset points", ha="right", va="top", fontsize=9,
                        color=color, annotation_clip=False)


def _core_points(frame, contexts, load):
    return {ctx: frame[(frame.ctx == ctx) & (frame.load == load)].set_index("arm") for ctx in contexts}


def _case_points(summary, sets):
    faulted = summary[summary.arm.isin(["R", "HR"])]
    out = {}
    for label, set_id in sets.items():
        rows = faulted[faulted.set_id == set_id]
        if len(rows) == 2 and set(rows.arm) == {"R", "HR"}:
            out[label] = rows.set_index("arm")
    return out


def _save(plt, fig, out_dir, name):
    path = os.path.join(out_dir, name)
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path


def _placeholder(plt, out_dir, name, title, message):
    fig, ax = plt.subplots(figsize=(9.0, 4.0))
    ax.axis("off")
    ax.set_title(title, fontsize=15)
    ax.text(0.5, 0.5, message, ha="center", va="center", fontsize=11, wrap=True)
    return _save(plt, fig, out_dir, name)


def _make_ttft(plt, np, main, contexts, loads, out_dir):
    fig, axes = plt.subplots(1, len(loads), figsize=(4.2 * len(loads) + 0.2, 5.7), sharey=True, squeeze=False)
    axes = axes[0]
    fig.subplots_adjust(left=0.10, right=0.98, top=0.74, bottom=0.32, wspace=0.18)
    _header(plt, fig, "Affected-request TTFT by context length",
            "Faulted runs target one 128-token block near the midpoint of the cached prefix")
    for index, (ax, (load, rate)) in enumerate(zip(axes, loads)):
        ax.set_title("%s load (%g background req/s)" % (load.title(), rate))
        points = _core_points(main, contexts, load)
        _plot_series(np, ax, points, "ttft_p50", scale=1000, spread=True, include_no_fault=True)
        ax.margins(x=0.10)
        _add_value_rows(np, ax, points, "ttft_p50", 1000, 2, labels=index == 0)
        ax.set_ylim(0, 22)
        ax.yaxis.set_major_locator(MultipleLocator(5))
        _style_axis(ax)
    axes[0].set_ylabel("Affected-request TTFT (s)")
    fig.supxlabel("Cached-context tier", y=0.105, fontsize=11)
    fig.text(0.5, 0.037, "Values below each panel are medians in seconds. Whiskers show observed ranges across five windows.",
             ha="center", fontsize=10)
    return _save(plt, fig, out_dir, FIGURES[0])


def _make_slo(plt, np, main, contexts, loads, out_dir):
    fig, axes = plt.subplots(2, len(loads), figsize=(4.2 * len(loads) + 0.2, 7.3), sharex=True, sharey="row", squeeze=False)
    fig.subplots_adjust(left=0.10, right=0.98, top=0.75, bottom=0.22, wspace=0.18, hspace=0.26)
    _header(plt, fig, "Requests meeting the joint SLO and goodput", "All offered requests, including the test request")
    for index, (load, rate) in enumerate(loads):
        top, bottom = axes[:, index]
        top.set_title("%s load (%g background req/s)" % (load.title(), rate))
        points = _core_points(main, contexts, load)
        _plot_series(np, top, points, "slo", include_no_fault=True)
        _plot_series(np, bottom, points, "goodput_b", include_no_fault=True)
        top.margins(x=0.10)
        top.set_ylim(0, 1.20)
        top.yaxis.set_major_locator(MultipleLocator(0.25))
        for x, values in enumerate(points.values()):
            try:
                repair = float(values.loc["HR", "slo"])
                recompute = float(values.loc["R", "slo"])
            except KeyError:
                continue
            shared = recompute == repair
            top.annotate("100%" if repair == 1 else "%.1f%%" % (100 * repair), (x, repair),
                         xytext=(0, 8), textcoords="offset points", ha="center", va="bottom",
                         color="0.25", fontsize=9)
            if not shared:
                top.annotate("%.1f%%" % (100 * recompute), (x, recompute), xytext=(0, -8),
                             textcoords="offset points", ha="center", va="top",
                             color=POLICIES[0][2], fontsize=9)
        bottom.set_ylim(0, 0.235)
        bottom.yaxis.set_major_locator(MultipleLocator(0.05))
        _add_value_rows(np, bottom, points, "goodput_b", 1, 3, labels=index == 0, shared_control=True)
        _style_axis(top)
        _style_axis(bottom)
    axes[0, 0].set_ylabel("Requests meeting SLO")
    axes[1, 0].set_ylabel("Goodput (req/s)")
    fig.text(0.5, 0.067, "Gray percentages apply to repair and no fault. Recompute is labeled in orange where it differs.",
             ha="center", fontsize=10)
    return _save(plt, fig, out_dir, FIGURES[1])


def _make_position(plt, np, main, summary, contexts, out_dir):
    position_contexts = [ctx for ctx in contexts
                         if all(s in set(summary.set_id) for s in ["P%sM_q1" % ctx.replace("K", ""),
                                                                   "M%sM_mid" % ctx.replace("K", ""),
                                                                   "P%sM_q3" % ctx.replace("K", "")])]
    if not position_contexts:
        return _placeholder(plt, out_dir, FIGURES[2], "Hole position",
                            "No position geometry in this slice.\nRun the position matrix to populate this figure.")
    fig, axes = plt.subplots(2, 2, figsize=(10.7, 7.0), sharex=True, squeeze=False)
    fig.subplots_adjust(left=0.09, right=0.98, top=0.75, bottom=0.155, wspace=0.26, hspace=0.31)
    _header(plt, fig, "Effect of the hole's position in the cached prefix",
            "Moderate load (0.15 background req/s), one missing 128-token block in faulted runs",
            horizontal_reference=True)
    positions = [25, 50, 75]
    for ax, ctx in zip(axes.flat, position_contexts):
        short = ctx.replace("K", "")
        points = _case_points(summary, {"25%": "P%sM_q1" % short, "50%": "M%sM_mid" % short,
                                        "75%": "P%sM_q3" % short})
        ax.set_title("%s context" % ctx)
        no_fault = _no_fault_reference(np, ax, summary, ctx, label_x=0.73)
        _plot_series(np, ax, points, "ttft_p50", scale=1000, spread=True, x_values=positions)
        ax.set_xlim(20, 80)
        if points:
            ax.set_ylim(0, max(rows.ttft_max.max() for rows in points.values()) / 1000 * 1.18)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        _style_axis(ax)
    for ax in axes[:, 0]:
        ax.set_ylabel("Affected-request TTFT (s)")
    fig.supxlabel("Hole start (% of cached prefix, nominal)", y=0.079)
    fig.text(0.5, 0.032, "Labels give median seconds. Whiskers show observed ranges. Y-axis ranges vary by context tier.",
             ha="center", fontsize=10)
    return _save(plt, fig, out_dir, FIGURES[2])


def _make_geometry(plt, np, main, summary, contexts, out_dir):
    geometry = [ctx for ctx in ["32K", "64K"] if ctx in contexts
                and all(s in set(summary.set_id) for s in ["M%sM_mid" % ctx.replace("K", ""),
                                                            "Z%sM_s256" % ctx.replace("K", "")])]
    if not geometry:
        return _placeholder(plt, out_dir, FIGURES[3], "Hole size and regions",
                            "No 32K/64K size or region cells in this slice.\nRun the sensitivity matrix to populate this figure.")
    fig, axes = plt.subplots(2, 2, figsize=(10.7, 7.6))
    fig.subplots_adjust(left=0.09, right=0.98, top=0.74, bottom=0.16, wspace=0.25, hspace=0.48)
    _header(plt, fig, "Effect of hole size and the number of missing regions",
            "Moderate load (0.15 background req/s)", horizontal_reference=True)
    for col, ctx in enumerate(geometry):
        short = ctx.replace("K", "")
        size_sets = {"128": "M%sM_mid" % short, "256": "Z%sM_s256" % short,
                     "512": "Z%sM_s512" % short, "1,024": "Z%sM_s1024" % short}
        region_sets = {"1": "P%sM_q1" % short, "2": "G%sM_g2" % short,
                       "3": "G%sM_g3" % short, "4": "G%sM_g4" % short}
        size = _case_points(summary, size_sets)
        regions = _case_points(summary, region_sets)
        limit = max([rows.ttft_max.max() for rows in [*size.values(), *regions.values()]] or [1]) / 1000 * 1.22
        for row, points, xlabel in [(0, size, "Tokens in one contiguous hole"),
                                    (1, regions, "Number of 128-token regions")]:
            ax = axes[row, col]
            if row == 0:
                ax.set_title("%s context" % ctx)
            _no_fault_reference(np, ax, summary, ctx)
            _plot_series(np, ax, points, "ttft_p50", scale=1000, spread=True,
                         x_values=range(len(points)))
            ax.set_xticks(range(len(points)), list(points))
            ax.set_xlim(-0.4, max(0, len(points) - 0.6))
            ax.set_ylim(0, limit)
            ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
            ax.set_xlabel(xlabel)
            _style_axis(ax)
    for ax in axes[:, 0]:
        ax.set_ylabel("Affected-request TTFT (s)")
    fig.text(0.5, 0.069, "Labels give median seconds. Whiskers show observed ranges. Y-axis ranges vary by context tier.",
             ha="center", fontsize=10)
    return _save(plt, fig, out_dir, FIGURES[3])


def _make_itl(plt, np, itl, contexts, loads, out_dir):
    if not len(itl):
        return _placeholder(plt, out_dir, FIGURES[4], "Tail inter-token latency",
                            "No per-request token records in this slice.")
    fig, axes = plt.subplots(2, len(loads), figsize=(4.4 * len(loads) + 0.2, 7.8), sharey="row", squeeze=False)
    fig.subplots_adjust(left=0.105, right=0.98, top=0.75, bottom=0.17, wspace=0.19, hspace=0.68)
    _header(plt, fig, "Tail inter-token latency over full windows",
            "Main matrix, gaps between consecutive token emissions within each request")
    for col, (load, rate) in enumerate(loads):
        axes[0, col].set_title("%s load (%g background req/s)" % (load.title(), rate))
        points = {ctx: itl[(itl.ctx == ctx) & (itl.load == load)].set_index("arm")
                  for ctx in contexts if len(itl[(itl.ctx == ctx) & (itl.load == load)])}
        if not points:
            continue
        for row, (metric, limit) in enumerate([("p99_ms", 2.5), ("max_ms", 3.25)]):
            ax = axes[row, col]
            _plot_series(np, ax, points, metric, scale=1000, include_no_fault=True)
            ax.set_ylim(0, limit)
            ax.yaxis.set_major_locator(MultipleLocator(0.5))
            _add_value_rows(np, ax, points, metric, 1000, 2, labels=col == 0, shared_control=True)
            _style_axis(ax)
    axes[0, 0].set_ylabel("p99 ITL (s)")
    axes[1, 0].set_ylabel("Maximum ITL (s)")
    fig.text(0.5, 0.052, "Each point pools token gaps over five measured windows at the indicated context length.",
             ha="center", fontsize=10)
    return _save(plt, fig, out_dir, FIGURES[4])


def _make_decode(plt, np, decode, contexts, loads, out_dir):
    long_context = "128K" if "128K" in contexts else contexts[-1]
    rows = decode[decode.ctx == long_context] if len(decode) else decode
    if not len(rows):
        return _placeholder(plt, out_dir, FIGURES[5], "Decode pauses",
                            "No D0/D1 decode records in this slice.")
    fig, axes = plt.subplots(1, len(loads), figsize=(4.23 * len(loads) + 0.01, 4.65), sharey=True, squeeze=False)
    axes = axes[0]
    fig.subplots_adjust(left=0.075, right=0.98, top=0.70, bottom=0.23, wspace=0.20)
    fig.suptitle("When the longest decode pauses occur at %s" % long_context, y=0.972, fontsize=16)
    fig.text(0.5, 0.895, "Client token reception times for D0 and D1", ha="center", fontsize=11)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=color, lw=2.2, label=label)
               for _, label, color, _, _ in POLICIES]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.858), ncols=2, frameon=False)
    for ax, (load, rate) in zip(axes, loads):
        here = rows[rows.load == load]
        for arm, _, color, _, _ in POLICIES:
            sub = here[here.arm == arm]
            for _, row in sub.iterrows():
                ax.hlines(int(row.window), float(row.max_gap_start_ms) / 1000,
                          float(row.max_gap_end_ms) / 1000, colors=color, linewidth=2.2)
        ax.axvline(0, color="0.45", linestyle=":", linewidth=1)
        ax.set_xlim(-0.4, 25.6)
        ax.set_xticks(range(0, 26, 5))
        ax.set_ylim(5.5, 0.5)
        ax.set_yticks(range(1, 6))
        ax.set_title("%s load (%g background req/s)" % (load.title(), rate))
        ax.set_xlabel("")
        _style_axis(ax)
    axes[0].set_ylabel("Measured window")
    fig.supxlabel("Seconds from X submission", y=0.10, fontsize=11)
    fig.text(0.5, 0.035, "Each segment spans the longest observed token gap on either D0 or D1 in that window.",
             ha="center", fontsize=10)
    return _save(plt, fig, out_dir, FIGURES[5])