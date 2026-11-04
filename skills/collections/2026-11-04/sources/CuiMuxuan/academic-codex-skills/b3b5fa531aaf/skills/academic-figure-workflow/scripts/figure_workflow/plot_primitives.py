"""Clean-room Matplotlib primitives used by the publication figure backend.

The functions accept deliberately small YAML-friendly panel mappings.  They
never infer scientific claims, create titles, or fabricate missing values.
Invalid data is returned as a deterministic P0 issue so package generation can
still leave an inspectable audit trail.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .contract import PublicationIssue
from .style_profiles import colour_for
from .text_markup import to_matplotlib_text


LINE_STYLES = ("-", "--", "-.", ":")
MARKERS = ("o", "s", "^", "D", "P", "X", "v", "<")
BAR_HATCHES = ("", "//", "..", "xx", "\\\\", "++")
LONG_CATEGORY_ROTATION = 35


@dataclass
class PanelRender:
    handles: list[Any] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    issues: list[PublicationIssue] = field(default_factory=list)


def _location(panel: dict[str, Any], index: int) -> str:
    return f"panels[{index}]({panel.get('id', panel.get('type', 'unknown'))})"


def _issue(severity: str, code: str, message: str, panel: dict[str, Any], index: int) -> PublicationIssue:
    return PublicationIssue(severity, code, message, _location(panel, index))


def _first_seen(values: Iterable[str]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            output.append(value)
    return output


def _mapping_value(panel: dict[str, Any], name: str, default: str | None = None) -> str | None:
    aliases = {
        "error": ("error", "se", "std", "yerr"),
        "ci_lower": ("ci_lower", "lower", "y_lower", "lower_bound"),
        "ci_upper": ("ci_upper", "upper", "y_upper", "upper_bound"),
    }.get(name, (name,))
    mapping = panel.get("mapping")
    data = panel.get("data")
    columns = data.get("columns") if isinstance(data, dict) else None
    for candidate in aliases:
        if isinstance(mapping, dict) and mapping.get(candidate) is not None:
            return str(mapping[candidate])
        if isinstance(columns, dict) and columns.get(candidate) is not None:
            return str(columns[candidate])
        if isinstance(data, dict) and data.get(candidate) is not None:
            return str(data[candidate])
        if panel.get(candidate) is not None and isinstance(panel[candidate], str):
            return str(panel[candidate])
    return default


def _as_label(value: Any, field: str) -> str:
    if value is None or str(value).strip() == "":
        raise ValueError(f"Missing categorical value for {field!r}.")
    return str(value)


def _as_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        raise ValueError(f"Missing numeric value for {field!r}.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for {field!r}: {value!r}.") from exc
    if not math.isfinite(number):
        raise ValueError(f"Non-finite numeric value for {field!r}: {value!r}.")
    return number


def _optional_number(value: Any, field: str) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return _as_number(value, field)


def _source_path(path_value: str, base_dir: Path) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else (base_dir / path).resolve()


def load_records(panel: dict[str, Any], base_dir: Path) -> list[dict[str, Any]]:
    """Load inline records or a CSV/TSV data source without a pandas dependency."""

    descriptor = panel.get("data")
    raw_records: Any = None
    source: str | None = None
    if isinstance(descriptor, list):
        raw_records = descriptor
    elif isinstance(descriptor, dict):
        raw_records = descriptor.get("records", descriptor.get("values"))
        source = descriptor.get("path", descriptor.get("source"))
    elif isinstance(descriptor, str):
        source = descriptor
    if raw_records is None:
        raw_records = panel.get("records", panel.get("values"))
    if source is None:
        source_value = panel.get("data_path", panel.get("source", panel.get("path")))
        if isinstance(source_value, str):
            source = source_value

    if raw_records is not None:
        if not isinstance(raw_records, list) or not all(isinstance(row, dict) for row in raw_records):
            raise ValueError("Inline panel data must be a list of mappings.")
        return [dict(row) for row in raw_records]
    if not source:
        raise ValueError("Panel needs inline data/records or a CSV/TSV data path.")

    path = _source_path(source, base_dir)
    if not path.is_file():
        raise ValueError(f"Data source not found: {path}")
    suffix = path.suffix.lower()
    if suffix not in {".csv", ".tsv"}:
        raise ValueError(f"Matplotlib panels accept CSV/TSV data, got {path.suffix!r}.")
    delimiter = "\t" if suffix == ".tsv" else ","
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        if not reader.fieldnames:
            raise ValueError(f"Data source has no header: {path}")
        return [dict(row) for row in reader]


def _configure_axis(ax: Any, panel: dict[str, Any]) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(direction="out", top=False, right=False)
    if panel.get("grid", False):
        ax.grid(axis="y", color="#BDBDBD", linewidth=0.45, alpha=0.45, zorder=0)
    # Give numeric end ticks enough headroom at final physical size.  Heatmaps
    # use fixed pixel cells and should retain their exact matrix bounds.
    panel_type = str(panel.get("type", "")).lower().replace("-", "_")
    if panel_type != "heatmap":
        try:
            ax.margins(y=float(panel.get("y_margin", 0.08)))
        except (TypeError, ValueError):
            ax.margins(y=0.08)
        # A locator may otherwise add a rounded tick just beyond the upper
        # data limit.  At final journal dimensions its label can spill beyond
        # the canvas even though the plotted data itself fits.
        from matplotlib.ticker import MaxNLocator

        ax.yaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3, prune="upper"))
        if panel_type in {"trend", "line", "scatter", "scatter_regression", "regression", "ablation"}:
            ax.xaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3, prune="both"))
    x_label = panel.get("x_label")
    y_label = panel.get("y_label")
    if x_label:
        ax.set_xlabel(to_matplotlib_text(str(x_label)))
    if y_label:
        ax.set_ylabel(to_matplotlib_text(str(y_label)))


def _category_tick_labels(ax: Any, categories: list[str], panel: dict[str, Any]) -> None:
    rotation = panel.get("x_tick_rotation")
    if rotation is None and any(len(category) > 12 for category in categories):
        rotation = LONG_CATEGORY_ROTATION
    ax.set_xticks(np.arange(len(categories)), [to_matplotlib_text(str(value)) for value in categories])
    if rotation:
        for label in ax.get_xticklabels():
            label.set_rotation(float(rotation))
            label.set_horizontalalignment("right")


def _legend(ax: Any, panel: dict[str, Any], has_series: bool, shared_legend: bool) -> None:
    if not has_series or shared_legend or panel.get("legend", True) is False:
        return
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        if panel.get("legend_loc"):
            ax.legend(handles, labels, loc=str(panel["legend_loc"]))
        else:
            # Keep the legend out of the data rectangle.  A default ``best``
            # legend is attractive in a notebook but regularly hides the
            # first bar or data points at final journal dimensions.
            ax.legend(
                handles,
                labels,
                loc="lower center",
                bbox_to_anchor=(0.5, 1.02),
                ncol=min(len(labels), 4),
                borderaxespad=0.0,
            )


def _records_with_defaults(
    records: list[dict[str, Any]],
    *,
    group_field: str | None,
    default_group: str = "Value",
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for record in records:
        item = dict(record)
        if not group_field or group_field not in item or item[group_field] is None or item[group_field] == "":
            item["__series__"] = default_group
        else:
            item["__series__"] = _as_label(item[group_field], group_field)
        normalized.append(item)
    return normalized


def _ordered(panel: dict[str, Any], key: str, discovered: list[str]) -> list[str]:
    explicit = panel.get(f"{key}_order")
    if explicit is None:
        return discovered
    if not isinstance(explicit, list) or not all(value is not None for value in explicit):
        raise ValueError(f"{key}_order must be a list.")
    requested = [str(value) for value in explicit]
    remainder = [value for value in discovered if value not in requested]
    return requested + remainder


def _series_style(panel: dict[str, Any], series: str, index: int) -> tuple[str, str, str]:
    colours = panel.get("colors")
    if not isinstance(colours, (dict, list)):
        colours = None
    return (
        colour_for(series, index, colours),
        LINE_STYLES[index % len(LINE_STYLES)],
        MARKERS[index % len(MARKERS)],
    )


def _grouped_bar(
    ax: Any,
    panel: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    shared_legend: bool,
) -> None:
    x_field = _mapping_value(panel, "x", "category")
    y_field = _mapping_value(panel, "y", "value")
    series_field = _mapping_value(panel, "series", "series")
    error_field = _mapping_value(panel, "error")
    if not x_field or not y_field:
        raise ValueError("grouped_bar requires x and y mappings.")
    records = _records_with_defaults(records, group_field=series_field)
    categories = _ordered(panel, "category", _first_seen(_as_label(row.get(x_field), x_field) for row in records))
    series = _ordered(panel, "series", _first_seen(row["__series__"] for row in records))
    if not categories or not series:
        raise ValueError("grouped_bar needs at least one category and series.")

    values: dict[tuple[str, str], tuple[float, float | None]] = {}
    for row in records:
        category = _as_label(row.get(x_field), x_field)
        key = (category, row["__series__"])
        if key in values:
            raise ValueError(f"Duplicate grouped-bar row for {key!r}.")
        values[key] = (_as_number(row.get(y_field), y_field), _optional_number(row.get(error_field), error_field) if error_field else None)

    centers = np.arange(len(categories), dtype=float)
    total_width = min(float(panel.get("total_width", 0.78)), 0.9)
    width = total_width / len(series)
    use_hatches = bool(panel.get("grayscale_hatches", len(series) > 1))
    for index, series_name in enumerate(series):
        offset = (index - (len(series) - 1) / 2.0) * width
        ys: list[float] = []
        errors: list[float] = []
        has_error = False
        for category in categories:
            value, error = values.get((category, series_name), (float("nan"), None))
            ys.append(value)
            errors.append(error if error is not None else 0.0)
            has_error = has_error or error is not None
        colour, _, _ = _series_style(panel, series_name, index)
        bars = ax.bar(
            centers + offset,
            ys,
            width=width * 0.92,
            label=to_matplotlib_text(series_name),
            color=colour,
            edgecolor="#222222",
            linewidth=max(0.35, ax.spines["bottom"].get_linewidth() * 0.8),
            hatch=BAR_HATCHES[index % len(BAR_HATCHES)] if use_hatches else None,
            zorder=2,
        )
        if has_error:
            ax.errorbar(
                centers + offset,
                ys,
                yerr=errors,
                fmt="none",
                color="#222222",
                capsize=2.2,
                linewidth=max(0.6, ax.spines["bottom"].get_linewidth()),
                zorder=3,
            )
        # The container label is what the legend needs; retaining this local
        # variable makes the visible bar geometry explicit for SVG consumers.
        _ = bars
    _category_tick_labels(ax, categories, panel)
    _configure_axis(ax, panel)
    _legend(ax, panel, len(series) > 1, shared_legend)


def _trend(
    ax: Any,
    panel: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    shared_legend: bool,
    draw_ci: bool,
) -> None:
    x_field = _mapping_value(panel, "x", "x")
    y_field = _mapping_value(panel, "y", "y")
    series_field = _mapping_value(panel, "series", "series")
    lower_field = _mapping_value(panel, "ci_lower")
    upper_field = _mapping_value(panel, "ci_upper")
    error_field = _mapping_value(panel, "error")
    if not x_field or not y_field:
        raise ValueError("trend requires x and y mappings.")
    records = _records_with_defaults(records, group_field=series_field)
    series = _ordered(panel, "series", _first_seen(row["__series__"] for row in records))
    for index, series_name in enumerate(series):
        entries = [row for row in records if row["__series__"] == series_name]
        points = sorted(
            ((_as_number(row.get(x_field), x_field), _as_number(row.get(y_field), y_field), row) for row in entries),
            key=lambda item: item[0],
        )
        xs = np.asarray([point[0] for point in points], dtype=float)
        ys = np.asarray([point[1] for point in points], dtype=float)
        colour, line_style, marker = _series_style(panel, series_name, index)
        ax.plot(xs, ys, label=to_matplotlib_text(series_name), color=colour, linestyle=line_style, marker=marker, zorder=3)
        if draw_ci:
            lowers: list[float] = []
            uppers: list[float] = []
            any_ci = False
            for _, value, row in points:
                lower = _optional_number(row.get(lower_field), lower_field) if lower_field else None
                upper = _optional_number(row.get(upper_field), upper_field) if upper_field else None
                error = _optional_number(row.get(error_field), error_field) if error_field else None
                if error is not None:
                    lower = value - error if lower is None else lower
                    upper = value + error if upper is None else upper
                if lower is None or upper is None:
                    lowers.append(value)
                    uppers.append(value)
                else:
                    if lower > upper:
                        raise ValueError("CI lower bound exceeds upper bound.")
                    lowers.append(lower)
                    uppers.append(upper)
                    any_ci = True
            if any_ci:
                ax.fill_between(xs, lowers, uppers, color=colour, alpha=0.18, linewidth=0, zorder=1)
    _configure_axis(ax, panel)
    _legend(ax, panel, len(series) > 1, shared_legend)


def _scatter_regression(
    ax: Any,
    panel: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    shared_legend: bool,
    include_regression: bool,
) -> None:
    x_field = _mapping_value(panel, "x", "x")
    y_field = _mapping_value(panel, "y", "y")
    series_field = _mapping_value(panel, "series", "series")
    if not x_field or not y_field:
        raise ValueError("scatter requires x and y mappings.")
    records = _records_with_defaults(records, group_field=series_field)
    series = _ordered(panel, "series", _first_seen(row["__series__"] for row in records))
    for index, series_name in enumerate(series):
        entries = [row for row in records if row["__series__"] == series_name]
        xs = np.asarray([_as_number(row.get(x_field), x_field) for row in entries], dtype=float)
        ys = np.asarray([_as_number(row.get(y_field), y_field) for row in entries], dtype=float)
        colour, line_style, marker = _series_style(panel, series_name, index)
        ax.scatter(
            xs,
            ys,
            label=to_matplotlib_text(series_name),
            color=colour,
            marker=marker,
            s=float(panel.get("marker_area", 28.0)),
            alpha=0.86,
            linewidth=0.45,
            edgecolors="white",
            zorder=3,
        )
        if include_regression:
            if len(xs) < 2 or np.unique(xs).size < 2:
                raise ValueError(f"Regression for series {series_name!r} needs at least two distinct x values.")
            slope, intercept = np.polyfit(xs, ys, 1)
            line_x = np.linspace(float(np.min(xs)), float(np.max(xs)), 100)
            ax.plot(line_x, slope * line_x + intercept, color=colour, linestyle=line_style, linewidth=1.15, zorder=2)
    _configure_axis(ax, panel)
    _legend(ax, panel, len(series) > 1, shared_legend)


def _dot_summary(
    ax: Any,
    panel: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    shared_legend: bool,
    seed: int,
) -> None:
    x_field = _mapping_value(panel, "x", "category")
    y_field = _mapping_value(panel, "y", "value")
    series_field = _mapping_value(panel, "series", "series")
    if not x_field or not y_field:
        raise ValueError("dot_summary requires x and y mappings.")
    records = _records_with_defaults(records, group_field=series_field)
    categories = _ordered(panel, "category", _first_seen(_as_label(row.get(x_field), x_field) for row in records))
    series = _ordered(panel, "series", _first_seen(row["__series__"] for row in records))
    total_width = min(float(panel.get("total_width", 0.64)), 0.82)
    step = total_width / max(1, len(series))
    rng = np.random.default_rng(seed)
    error_mode = str(panel.get("summary_error", "sem")).lower()
    for series_index, series_name in enumerate(series):
        colour, _, marker = _series_style(panel, series_name, series_index)
        offset = (series_index - (len(series) - 1) / 2.0) * step
        label_used = False
        for category_index, category in enumerate(categories):
            values = np.asarray(
                [
                    _as_number(row.get(y_field), y_field)
                    for row in records
                    if _as_label(row.get(x_field), x_field) == category and row["__series__"] == series_name
                ],
                dtype=float,
            )
            if values.size == 0:
                continue
            jitter = rng.uniform(-step * 0.18, step * 0.18, size=values.size)
            ax.scatter(
                np.full(values.size, category_index + offset) + jitter,
                values,
                label=to_matplotlib_text(series_name) if not label_used else "_nolegend_",
                color=colour,
                marker=marker,
                s=float(panel.get("marker_area", 23.0)),
                alpha=0.68,
                linewidth=0.35,
                edgecolors="white",
                zorder=2,
            )
            label_used = True
            mean = float(np.mean(values))
            if error_mode == "none" or values.size == 1:
                error = 0.0
            elif error_mode == "sd":
                error = float(np.std(values, ddof=1))
            elif error_mode == "sem":
                error = float(np.std(values, ddof=1) / math.sqrt(values.size))
            else:
                raise ValueError("summary_error must be one of sem, sd, or none.")
            ax.errorbar(
                category_index + offset,
                mean,
                yerr=error,
                fmt="_",
                color="#1A1A1A",
                markersize=10.0,
                capsize=2.2,
                linewidth=0.9,
                zorder=4,
            )
    _category_tick_labels(ax, categories, panel)
    _configure_axis(ax, panel)
    _legend(ax, panel, len(series) > 1, shared_legend)


def _heatmap(ax: Any, panel: dict[str, Any], records: list[dict[str, Any]]) -> None:
    matrix = panel.get("matrix")
    x_labels = panel.get("x_labels")
    y_labels = panel.get("y_labels")
    if matrix is not None:
        if not isinstance(matrix, list) or not matrix or not all(isinstance(row, list) and row for row in matrix):
            raise ValueError("heatmap.matrix must be a non-empty rectangular list.")
        widths = {len(row) for row in matrix}
        if len(widths) != 1:
            raise ValueError("heatmap.matrix must be rectangular.")
        values = np.asarray(
            [[_as_number(value, "matrix") for value in row] for row in matrix], dtype=float
        )
        x_labels = x_labels or [str(index + 1) for index in range(values.shape[1])]
        y_labels = y_labels or [str(index + 1) for index in range(values.shape[0])]
    else:
        x_field = _mapping_value(panel, "x", "x")
        y_field = _mapping_value(panel, "y", "y")
        value_field = _mapping_value(panel, "value", _mapping_value(panel, "z", "value"))
        if not x_field or not y_field or not value_field:
            raise ValueError("heatmap requires x, y, and value mappings.")
        x_values = _ordered(panel, "x", _first_seen(_as_label(row.get(x_field), x_field) for row in records))
        y_values = _ordered(panel, "y", _first_seen(_as_label(row.get(y_field), y_field) for row in records))
        values = np.full((len(y_values), len(x_values)), np.nan, dtype=float)
        x_index = {value: index for index, value in enumerate(x_values)}
        y_index = {value: index for index, value in enumerate(y_values)}
        for row in records:
            x_value = _as_label(row.get(x_field), x_field)
            y_value = _as_label(row.get(y_field), y_field)
            position = (y_index[y_value], x_index[x_value])
            if not np.isnan(values[position]):
                raise ValueError(f"Duplicate heatmap cell ({x_value!r}, {y_value!r}).")
            values[position] = _as_number(row.get(value_field), value_field)
        x_labels, y_labels = x_values, y_values

    cmap = str(panel.get("cmap", "viridis"))
    if cmap.lower() in {"jet", "rainbow", "gist_rainbow", "hsv"}:
        raise ValueError(f"{cmap!r} is not an accessible scientific heatmap palette.")
    image = ax.imshow(
        values,
        cmap=cmap,
        aspect=str(panel.get("aspect", "auto")),
        vmin=panel.get("vmin"),
        vmax=panel.get("vmax"),
        interpolation="nearest",
    )
    ax.set_xticks(np.arange(len(x_labels)), [to_matplotlib_text(str(value)) for value in x_labels])
    ax.set_yticks(np.arange(len(y_labels)), [to_matplotlib_text(str(value)) for value in y_labels])
    if len(x_labels) > 7 or any(len(str(value)) > 12 for value in x_labels):
        for label in ax.get_xticklabels():
            label.set_rotation(float(panel.get("x_tick_rotation", LONG_CATEGORY_ROTATION)))
            label.set_horizontalalignment("right")
    colorbar = ax.figure.colorbar(image, ax=ax, pad=0.025, fraction=0.05)
    if panel.get("colorbar_label"):
        colorbar.set_label(str(panel["colorbar_label"]))
    if panel.get("annotate", False):
        finite = values[np.isfinite(values)]
        midpoint = float((np.min(finite) + np.max(finite)) / 2) if finite.size else 0.0
        for row_index in range(values.shape[0]):
            for column_index in range(values.shape[1]):
                value = values[row_index, column_index]
                if np.isfinite(value):
                    colour = "white" if value > midpoint else "#1A1A1A"
                    ax.text(column_index, row_index, f"{value:.2g}", ha="center", va="center", color=colour)
    _configure_axis(ax, panel)


def draw_panel(
    ax: Any,
    panel: dict[str, Any],
    *,
    base_dir: Path,
    shared_legend: bool,
    panel_index: int,
    seed: int,
) -> PanelRender:
    """Render one panel and turn all panel-data failures into P0 audit issues."""

    result = PanelRender()
    panel_type = str(panel.get("type", "")).lower().replace("-", "_")
    aliases = {
        "bar": "grouped_bar",
        "groupedbar": "grouped_bar",
        "line": "trend",
        "trend_ci": "trend",
        "scatter_regression": "scatter",
        "regression": "scatter",
        "dots": "dot_summary",
        "dotplot": "dot_summary",
    }
    panel_type = aliases.get(panel_type, panel_type)
    try:
        records = load_records(panel, base_dir)
        if not records and panel_type != "heatmap":
            raise ValueError("Panel data has no rows.")
        if panel_type == "grouped_bar" or panel_type == "benchmark":
            _grouped_bar(ax, panel, records, shared_legend=shared_legend)
        elif panel_type == "trend":
            _trend(ax, panel, records, shared_legend=shared_legend, draw_ci=True)
        elif panel_type == "scatter":
            _scatter_regression(
                ax,
                panel,
                records,
                shared_legend=shared_legend,
                include_regression=bool(panel.get("regression", str(panel.get("type", "")).lower() in {"regression", "scatter_regression"})),
            )
        elif panel_type == "dot_summary":
            _dot_summary(ax, panel, records, shared_legend=shared_legend, seed=seed)
        elif panel_type == "heatmap":
            _heatmap(ax, panel, records)
        elif panel_type == "ablation":
            x_field = _mapping_value(panel, "x", "x")
            if x_field and records:
                try:
                    _as_number(records[0].get(x_field), x_field)
                except ValueError:
                    _grouped_bar(ax, panel, records, shared_legend=shared_legend)
                else:
                    _trend(ax, panel, records, shared_legend=shared_legend, draw_ci=False)
            else:
                raise ValueError("ablation requires data and an x mapping.")
        else:
            raise ValueError(f"Unsupported quantitative panel type: {panel_type or '<missing>'}.")
        handles, labels = ax.get_legend_handles_labels()
        result.handles = list(handles)
        result.labels = list(labels)
    except Exception as exc:  # noqa: BLE001 - invalid panel specs must become auditable P0 issues.
        ax.cla()
        ax.set_axis_off()
        result.issues.append(_issue("P0", "PLOT_DATA_INVALID", str(exc), panel, panel_index))
    return result
