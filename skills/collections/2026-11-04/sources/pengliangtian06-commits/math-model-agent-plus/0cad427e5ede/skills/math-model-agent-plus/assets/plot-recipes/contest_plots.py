#!/usr/bin/env python3
"""Competition-focused figure recipes with provenance QA.

Formal runs require a real CSV through ``--input``. Deterministic simulated data
exists only behind ``--demo`` and is always marked ``synthetic: true``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Callable


DEPENDENCY_ERROR: Exception | None = None
try:
    import numpy as np
    import matplotlib as mpl

    mpl.use("Agg")
    import matplotlib.pyplot as plt
except ImportError as exc:
    DEPENDENCY_ERROR = exc


PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#4D4D4D"]
MM_PER_INCH = 25.4


def require_dependencies() -> None:
    if DEPENDENCY_ERROR is not None:
        raise RuntimeError("contest_plots.py requires numpy and matplotlib") from DEPENDENCY_ERROR


def style() -> None:
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "Liberation Sans"],
            "font.size": 8,
            "axes.labelsize": 8,
            "axes.titlesize": 9,
            "xtick.labelsize": 7,
            "ytick.labelsize": 7,
            "legend.fontsize": 7,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.linewidth": 0.7,
            "lines.linewidth": 1.4,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "savefig.facecolor": "white",
        }
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rows_from_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        rows = [dict(row) for row in reader]
    if not rows:
        raise ValueError("CSV contains no rows")
    return rows


def numeric(row: dict[str, Any], column: str, row_number: int) -> float:
    try:
        value = float(row[column])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"row {row_number}: {column!r} is missing or non-numeric") from exc
    if not math.isfinite(value):
        raise ValueError(f"row {row_number}: {column!r} must be finite")
    return value


def columns_present(rows: list[dict[str, Any]], columns: list[str]) -> None:
    missing = [column for column in columns if column not in rows[0]]
    if missing:
        raise ValueError("missing CSV columns: " + ", ".join(missing))


def first_seen(values: list[str]) -> list[str]:
    output: list[str] = []
    for value in values:
        if value not in output:
            output.append(value)
    return output


def figure(args: argparse.Namespace) -> tuple[Any, Any]:
    fig, ax = plt.subplots(figsize=(args.width_mm / MM_PER_INCH, args.height_mm / MM_PER_INCH))
    fig.subplots_adjust(left=0.16, right=0.97, bottom=0.16, top=0.94)
    return fig, ax


def save(fig: Any, output: Path) -> dict[str, str]:
    if output.suffix.lower() in {".pdf", ".svg", ".png"}:
        output = output.with_suffix("")
    output.parent.mkdir(parents=True, exist_ok=True)
    paths = {suffix: output.with_suffix(f".{suffix}") for suffix in ("pdf", "svg", "png")}
    fig.savefig(paths["pdf"], bbox_inches="tight")
    fig.savefig(paths["svg"], bbox_inches="tight")
    fig.savefig(paths["png"], dpi=300, bbox_inches="tight")
    plt.close(fig)
    return {key: str(value) for key, value in paths.items()}


def output_paths(output: Path) -> list[Path]:
    base = output.with_suffix("") if output.suffix.lower() in {".pdf", ".svg", ".png"} else output
    return [base.with_suffix(f".{suffix}") for suffix in ("pdf", "svg", "png")]


def qa(args: argparse.Namespace, kind: str, rows: int, mapping: dict[str, Any], parameters: dict[str, Any]) -> dict[str, Any]:
    source_path = args.input.as_posix() if args.input is not None else None
    return {
        "schema_version": "1.0",
        "figure_id": args.figure_id,
        "kind": kind,
        "synthetic": bool(args.demo),
        "source_data": "<explicit-demo-data>" if args.demo else source_path,
        "source_sha256": {} if args.demo else {source_path: sha256(args.input)},
        "generator_sha256": sha256(Path(__file__).resolve()),
        "rows_input": rows,
        "rows_plotted": rows,
        "mapping": mapping,
        "parameters": parameters,
        "visual_inspection": "not_checked",
        "notes": ["No data sampling is performed.", "Review rendered outputs at final paper size."],
    }


def demo(kind: str) -> list[dict[str, Any]]:
    rng = np.random.default_rng(20260802)
    if kind == "prediction":
        actual = np.linspace(10, 100, 50)
        predicted = actual + rng.normal(0, 6, len(actual))
        return [{"actual": a, "predicted": p, "lower": p - 9, "upper": p + 9} for a, p in zip(actual, predicted)]
    if kind == "residual":
        fitted = np.linspace(0, 100, 80)
        return [{"fitted": x, "residual": rng.normal(0, 3 + x / 40)} for x in fitted]
    if kind == "convergence":
        return [{"iteration": i, "objective": 100 + 800 * math.exp(-i / 18), "run": f"seed-{seed}"} for seed in (1, 2, 3) for i in range(61)]
    if kind == "stability":
        return [{"seed": seed, "value": 0.88 + rng.normal(0, 0.012), "model": model} for model in ("Baseline", "Candidate") for seed in range(20)]
    if kind == "sensitivity":
        return [{"parameter": name, "low": base - width, "base": base, "high": base + width * 0.8} for name, base, width in (("Demand", 120, 24), ("Capacity", 120, 14), ("Cost", 120, 9), ("Rate", 120, 6))]
    if kind == "model-comparison":
        return [{"model": model, "metric": "RMSE", "value": value, "lower": value - 0.3, "upper": value + 0.3} for model, value in (("Naive", 8.1), ("Linear", 6.2), ("Tree", 5.4))]
    if kind == "ranking-contribution":
        return [{"item": item, "component": component, "value": value} for item, values in (("A", (0.35, 0.20, 0.15)), ("B", (0.25, 0.22, 0.12)), ("C", (0.18, 0.21, 0.11))) for component, value in zip(("Quality", "Cost", "Risk"), values)]
    if kind == "pareto-constraint":
        x = rng.uniform(0, 10, 90)
        y = 12 - x + rng.normal(0, 2, len(x))
        return [{"x": a, "y": b, "feasible": "true" if a + b <= 13 else "false", "label": f"S{i+1}"} for i, (a, b) in enumerate(zip(x, y))]
    raise ValueError(f"unknown demo: {kind}")


def load(args: argparse.Namespace, kind: str) -> list[dict[str, Any]]:
    if args.demo:
        return demo(kind)
    if args.input is None:
        raise ValueError("formal runs require --input CSV; --demo is test-only")
    if not args.input.is_file():
        raise ValueError(f"input CSV not found: {args.input}")
    return rows_from_csv(args.input)


def plot_prediction(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "prediction")
    columns_present(rows, [args.actual_col, args.predicted_col])
    actual = np.array([numeric(row, args.actual_col, i) for i, row in enumerate(rows, 2)])
    predicted = np.array([numeric(row, args.predicted_col, i) for i, row in enumerate(rows, 2)])
    fig, ax = figure(args)
    ax.scatter(actual, predicted, s=18, facecolor=PALETTE[0], edgecolor="white", linewidth=0.35, alpha=0.8)
    low, high = min(actual.min(), predicted.min()), max(actual.max(), predicted.max())
    ax.plot([low, high], [low, high], color="#333333", linestyle="--", label="Ideal")
    if args.lower_col and args.upper_col and args.lower_col in rows[0] and args.upper_col in rows[0]:
        order = np.argsort(actual)
        lower = np.array([numeric(row, args.lower_col, i) for i, row in enumerate(rows, 2)])[order]
        upper = np.array([numeric(row, args.upper_col, i) for i, row in enumerate(rows, 2)])[order]
        ax.fill_between(actual[order], lower, upper, color=PALETTE[0], alpha=0.14, label="Interval")
    ax.set(xlabel=args.actual_label, ylabel=args.predicted_label)
    ax.legend()
    return fig, qa(args, "prediction", len(rows), {"x": args.actual_col, "y": args.predicted_col}, {})


def plot_residual(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "residual")
    columns_present(rows, [args.fitted_col, args.residual_col])
    fitted = np.array([numeric(row, args.fitted_col, i) for i, row in enumerate(rows, 2)])
    residual = np.array([numeric(row, args.residual_col, i) for i, row in enumerate(rows, 2)])
    fig, ax = figure(args)
    ax.scatter(fitted, residual, s=16, color=PALETTE[1], alpha=0.72, edgecolor="white", linewidth=0.3)
    ax.axhline(0, color="#333333", linestyle="--")
    order = np.argsort(fitted)
    window = max(3, len(rows) // 12)
    smooth = np.convolve(residual[order], np.ones(window) / window, mode="valid")
    ax.plot(fitted[order][window - 1 :], smooth, color=PALETTE[0], label="Moving mean")
    ax.set(xlabel=args.fitted_label, ylabel=args.residual_label)
    ax.legend()
    return fig, qa(args, "residual", len(rows), {"x": args.fitted_col, "y": args.residual_col}, {"smoothing_window": window})


def plot_convergence(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "convergence")
    columns_present(rows, [args.iteration_col, args.objective_col])
    groups = first_seen([str(row.get(args.run_col, "run")) for row in rows])
    fig, ax = figure(args)
    for index, group in enumerate(groups):
        selected = [row for row in rows if str(row.get(args.run_col, "run")) == group]
        points = sorted((numeric(row, args.iteration_col, i), numeric(row, args.objective_col, i)) for i, row in enumerate(selected, 2))
        ax.plot([p[0] for p in points], [p[1] for p in points], color=PALETTE[index % len(PALETTE)], alpha=0.9, label=group)
    ax.set(xlabel=args.iteration_label, ylabel=args.objective_label)
    if len(groups) > 1:
        ax.legend()
    return fig, qa(args, "convergence", len(rows), {"x": args.iteration_col, "y": args.objective_col, "group": args.run_col}, {})


def plot_stability(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "stability")
    columns_present(rows, [args.value_col, args.model_col])
    groups = first_seen([str(row[args.model_col]) for row in rows])
    values = [[numeric(row, args.value_col, i) for i, row in enumerate(rows, 2) if str(row[args.model_col]) == group] for group in groups]
    fig, ax = figure(args)
    boxes = ax.boxplot(values, labels=groups, patch_artist=True, widths=0.55, showfliers=False)
    for index, (box, group_values) in enumerate(zip(boxes["boxes"], values)):
        box.set(facecolor=PALETTE[index % len(PALETTE)], alpha=0.23, edgecolor=PALETTE[index % len(PALETTE)])
        jitter = np.linspace(-0.10, 0.10, len(group_values))
        ax.scatter(np.full(len(group_values), index + 1) + jitter, group_values, s=13, color=PALETTE[index % len(PALETTE)], alpha=0.75)
    ax.set(ylabel=args.value_label)
    return fig, qa(args, "stability", len(rows), {"group": args.model_col, "value": args.value_col}, {})


def plot_sensitivity(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "sensitivity")
    columns_present(rows, [args.parameter_col, args.low_col, args.base_col, args.high_col])
    parsed = [(str(row[args.parameter_col]), numeric(row, args.low_col, i), numeric(row, args.base_col, i), numeric(row, args.high_col, i)) for i, row in enumerate(rows, 2)]
    parsed.sort(key=lambda item: max(abs(item[1] - item[2]), abs(item[3] - item[2])))
    names = [item[0] for item in parsed]
    lows = np.array([item[1] - item[2] for item in parsed])
    highs = np.array([item[3] - item[2] for item in parsed])
    y = np.arange(len(parsed))
    fig, ax = figure(args)
    ax.barh(y, lows, color=PALETTE[0], alpha=0.8, label="Low scenario")
    ax.barh(y, highs, color=PALETTE[1], alpha=0.8, label="High scenario")
    ax.axvline(0, color="#333333", linewidth=0.8)
    ax.set(yticks=y, yticklabels=names, xlabel=args.change_label)
    ax.legend()
    return fig, qa(args, "sensitivity", len(rows), {"parameter": args.parameter_col, "low": args.low_col, "base": args.base_col, "high": args.high_col}, {})


def plot_model_comparison(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "model-comparison")
    columns_present(rows, [args.model_col, args.value_col])
    if args.metric and args.metric_col in rows[0]:
        rows = [row for row in rows if str(row[args.metric_col]) == args.metric]
    if not rows:
        raise ValueError("no rows remain for the requested metric")
    labels = [str(row[args.model_col]) for row in rows]
    values = np.array([numeric(row, args.value_col, i) for i, row in enumerate(rows, 2)])
    y = np.arange(len(rows))
    fig, ax = figure(args)
    xerr = None
    if args.lower_col in rows[0] and args.upper_col in rows[0]:
        lower = np.array([numeric(row, args.lower_col, i) for i, row in enumerate(rows, 2)])
        upper = np.array([numeric(row, args.upper_col, i) for i, row in enumerate(rows, 2)])
        xerr = np.vstack((values - lower, upper - values))
    ax.errorbar(values, y, xerr=xerr, fmt="o", color=PALETTE[0], capsize=3)
    ax.set(yticks=y, yticklabels=labels, xlabel=args.value_label)
    ax.grid(axis="x", color="#D9D9D9", linewidth=0.5)
    return fig, qa(args, "model-comparison", len(rows), {"model": args.model_col, "value": args.value_col}, {"metric": args.metric})


def plot_ranking_contribution(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "ranking-contribution")
    columns_present(rows, [args.item_col, args.component_col, args.value_col])
    items = first_seen([str(row[args.item_col]) for row in rows])
    components = first_seen([str(row[args.component_col]) for row in rows])
    matrix = np.zeros((len(items), len(components)))
    for i, row in enumerate(rows, 2):
        matrix[items.index(str(row[args.item_col])), components.index(str(row[args.component_col]))] += numeric(row, args.value_col, i)
    order = np.argsort(matrix.sum(axis=1))
    matrix, items = matrix[order], [items[index] for index in order]
    fig, ax = figure(args)
    left = np.zeros(len(items))
    for index, component in enumerate(components):
        ax.barh(np.arange(len(items)), matrix[:, index], left=left, color=PALETTE[index % len(PALETTE)], label=component)
        left += matrix[:, index]
    ax.set(yticks=np.arange(len(items)), yticklabels=items, xlabel=args.value_label)
    ax.legend(loc="best")
    return fig, qa(args, "ranking-contribution", len(rows), {"item": args.item_col, "component": args.component_col, "value": args.value_col}, {})


def pareto_front(x: np.ndarray, y: np.ndarray, minimize_x: bool, minimize_y: bool) -> list[int]:
    transformed = np.column_stack((x if minimize_x else -x, y if minimize_y else -y))
    front: list[int] = []
    for index, point in enumerate(transformed):
        dominated = np.any(np.all(transformed <= point, axis=1) & np.any(transformed < point, axis=1))
        if not dominated:
            front.append(index)
    return sorted(front, key=lambda index: x[index])


def plot_pareto_constraint(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    rows = load(args, "pareto-constraint")
    columns_present(rows, [args.x_col, args.y_col, args.feasible_col])
    x = np.array([numeric(row, args.x_col, i) for i, row in enumerate(rows, 2)])
    y = np.array([numeric(row, args.y_col, i) for i, row in enumerate(rows, 2)])
    feasible = np.array([str(row[args.feasible_col]).strip().lower() in {"1", "true", "yes", "y", "feasible"} for row in rows])
    fig, ax = figure(args)
    ax.scatter(x[~feasible], y[~feasible], marker="x", color="#888888", alpha=0.65, label="Infeasible")
    ax.scatter(x[feasible], y[feasible], s=22, color=PALETTE[0], alpha=0.8, label="Feasible")
    feasible_indices = np.flatnonzero(feasible)
    if len(feasible_indices):
        local = pareto_front(x[feasible], y[feasible], args.x_direction == "min", args.y_direction == "min")
        frontier = feasible_indices[local]
        ax.plot(x[frontier], y[frontier], color=PALETTE[1], marker="o", label="Pareto frontier")
    ax.set(xlabel=args.x_label, ylabel=args.y_label)
    ax.legend()
    return fig, qa(args, "pareto-constraint", len(rows), {"x": args.x_col, "y": args.y_col, "feasible": args.feasible_col}, {"x_direction": args.x_direction, "y_direction": args.y_direction})


def common(parser: argparse.ArgumentParser, width: float = 120, height: float = 85) -> None:
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path)
    source.add_argument("--demo", action="store_true")
    parser.add_argument("--figure-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--force", action="store_true", help="replace existing generated figure files")
    parser.add_argument("--width-mm", type=float, default=width)
    parser.add_argument("--height-mm", type=float, default=height)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="kind", required=True)

    p = sub.add_parser("prediction", help="observed versus predicted values")
    common(p); p.add_argument("--actual-col", default="actual"); p.add_argument("--predicted-col", default="predicted"); p.add_argument("--lower-col", default="lower"); p.add_argument("--upper-col", default="upper"); p.add_argument("--actual-label", default="Observed"); p.add_argument("--predicted-label", default="Predicted"); p.set_defaults(plotter=plot_prediction)

    p = sub.add_parser("residual", help="residual diagnostic")
    common(p); p.add_argument("--fitted-col", default="fitted"); p.add_argument("--residual-col", default="residual"); p.add_argument("--fitted-label", default="Fitted value"); p.add_argument("--residual-label", default="Residual"); p.set_defaults(plotter=plot_residual)

    p = sub.add_parser("convergence", help="solver convergence traces")
    common(p); p.add_argument("--iteration-col", default="iteration"); p.add_argument("--objective-col", default="objective"); p.add_argument("--run-col", default="run"); p.add_argument("--iteration-label", default="Iteration"); p.add_argument("--objective-label", default="Objective"); p.set_defaults(plotter=plot_convergence)

    p = sub.add_parser("stability", help="multi-seed stability distribution")
    common(p); p.add_argument("--model-col", default="model"); p.add_argument("--value-col", default="value"); p.add_argument("--value-label", default="Metric value"); p.set_defaults(plotter=plot_stability)

    p = sub.add_parser("sensitivity", help="low/base/high sensitivity tornado")
    common(p); p.add_argument("--parameter-col", default="parameter"); p.add_argument("--low-col", default="low"); p.add_argument("--base-col", default="base"); p.add_argument("--high-col", default="high"); p.add_argument("--change-label", default="Change from baseline"); p.set_defaults(plotter=plot_sensitivity)

    p = sub.add_parser("model-comparison", help="model point estimates and intervals")
    common(p); p.add_argument("--model-col", default="model"); p.add_argument("--metric-col", default="metric"); p.add_argument("--metric"); p.add_argument("--value-col", default="value"); p.add_argument("--lower-col", default="lower"); p.add_argument("--upper-col", default="upper"); p.add_argument("--value-label", default="Metric value"); p.set_defaults(plotter=plot_model_comparison)

    p = sub.add_parser("ranking-contribution", help="stacked ranking contributions")
    common(p); p.add_argument("--item-col", default="item"); p.add_argument("--component-col", default="component"); p.add_argument("--value-col", default="value"); p.add_argument("--value-label", default="Score contribution"); p.set_defaults(plotter=plot_ranking_contribution)

    p = sub.add_parser("pareto-constraint", help="feasibility and Pareto frontier")
    common(p); p.add_argument("--x-col", default="x"); p.add_argument("--y-col", default="y"); p.add_argument("--feasible-col", default="feasible"); p.add_argument("--x-direction", choices=("min", "max"), default="min"); p.add_argument("--y-direction", choices=("min", "max"), default="min"); p.add_argument("--x-label", default="Objective 1"); p.add_argument("--y-label", default="Objective 2"); p.set_defaults(plotter=plot_pareto_constraint)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        require_dependencies()
        style()
        if args.width_mm <= 0 or args.height_mm <= 0:
            raise ValueError("figure dimensions must be positive")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.figure_id):
            raise ValueError("--figure-id must use ASCII letters, digits, dots, underscores, or hyphens")
        if not args.demo:
            root = Path.cwd().resolve()
            for label, path in (("--input", args.input), ("--output", args.output)):
                if path.is_absolute():
                    raise ValueError(f"formal runs require a project-relative {label} path")
                try:
                    path.resolve().relative_to(root)
                except ValueError as exc:
                    raise ValueError(f"{label} escapes the current project directory") from exc
        qa_path = args.output.with_suffix("").with_suffix(".qa.json")
        existing = [path for path in [*output_paths(args.output), qa_path] if path.exists()]
        if existing and not args.force:
            raise ValueError("refusing to overwrite generated files without --force: " + ", ".join(map(str, existing)))
        fig, record = args.plotter(args)
        outputs = save(fig, args.output)
        output_sha256 = {path: sha256(Path(path)) for path in outputs.values()}
        qa_path.write_text(
            json.dumps(
                {**record, "outputs": outputs, "output_sha256": output_sha256},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(json.dumps({"outputs": outputs, "qa": str(qa_path)}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
