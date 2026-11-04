"""Matplotlib renderer for reproducible publication figure packages.

This module is intentionally independent of the retired panel-spec generator.
It consumes the versioned FigureSpec contract, produces physical-size vector and
raster exports, and records renderer-local P0/P1 defects instead of presenting
an incomplete figure as publishable.
"""

from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any
import warnings

from .contract import BuildContext, BuildResult, OptionalCapabilityError, PublicationIssue
from .plot_primitives import draw_panel
from .style_profiles import (
    MAX_HEIGHT_MM,
    build_rcparams,
    contains_cjk,
    mm_to_inches,
    profile_dimensions,
    resolve_cjk_font,
    resolve_profile,
    spec_requires_cjk,
)


PNG_DPI = 450
PREVIEW_DPI = 150
MAX_IN_PLOT_TITLE_CHARS = 42
PANEL_LABELS = tuple("abcdefghijklmnopqrstuvwxyz")


def _import_matplotlib() -> tuple[Any, Any]:
    try:
        import matplotlib

        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise OptionalCapabilityError(
            "Matplotlib rendering requires matplotlib and numpy; install requirements-figure-optional.txt."
        ) from exc
    return matplotlib, plt


def _issue(severity: str, code: str, message: str, location: str = "") -> PublicationIssue:
    return PublicationIssue(severity, code, message, location)


def _positive_int(value: Any, default: int, name: str, issues: list[PublicationIssue]) -> int:
    if value is None:
        return default
    try:
        integer = int(value)
    except (TypeError, ValueError):
        issues.append(_issue("P0", "LAYOUT_INVALID", f"layout.{name} must be a positive integer.", "layout"))
        return default
    if integer < 1:
        issues.append(_issue("P0", "LAYOUT_INVALID", f"layout.{name} must be a positive integer.", "layout"))
        return default
    return integer


def _layout(spec: dict[str, Any], panel_count: int, issues: list[PublicationIssue]) -> tuple[dict[str, Any], int, int, bool]:
    raw_layout = spec.get("layout", {})
    if not isinstance(raw_layout, dict):
        issues.append(_issue("P0", "LAYOUT_INVALID", "layout must be a mapping.", "layout"))
        raw_layout = {}
    default_columns = 1 if panel_count == 1 else 2
    columns = _positive_int(raw_layout.get("columns"), default_columns, "columns", issues)
    requested_rows = raw_layout.get("rows")
    rows = _positive_int(requested_rows, math.ceil(panel_count / columns), "rows", issues)
    if rows * columns < panel_count:
        issues.append(
            _issue(
                "P0",
                "LAYOUT_TOO_SMALL",
                f"layout has {rows * columns} cells for {panel_count} panels.",
                "layout",
            )
        )
        rows = math.ceil(panel_count / columns)
    shared_value = raw_layout.get("shared_legend", False)
    shared_legend = bool(shared_value) and str(shared_value).lower() not in {"false", "none", "off", "0"}
    return raw_layout, rows, columns, shared_legend


def _requested_height(layout: dict[str, Any], issues: list[PublicationIssue]) -> float | None:
    value = layout.get("height_mm")
    if value is None:
        return None
    try:
        height = float(value)
    except (TypeError, ValueError):
        issues.append(_issue("P0", "HEIGHT_INVALID", "layout.height_mm must be numeric.", "layout.height_mm"))
        return None
    if height <= 0:
        issues.append(_issue("P0", "HEIGHT_INVALID", "layout.height_mm must be positive.", "layout.height_mm"))
        return None
    return height


def _in_plot_text_issues(spec: dict[str, Any], panels: list[dict[str, Any]]) -> list[PublicationIssue]:
    issues: list[PublicationIssue] = []
    figure = spec.get("figure", {})
    if isinstance(figure, dict) and len(str(figure.get("title", ""))) > MAX_IN_PLOT_TITLE_CHARS:
        issues.append(
            _issue(
                "P1",
                "LONG_IN_PLOT_TITLE",
                "Long figure titles belong in the external caption, not in the plot canvas.",
                "figure.title",
            )
        )
    for index, panel in enumerate(panels):
        title = panel.get("title")
        if title is not None and len(str(title).strip()) > MAX_IN_PLOT_TITLE_CHARS:
            issues.append(
                _issue(
                    "P1",
                    "LONG_IN_PLOT_TITLE",
                    "Long panel titles belong in the external caption or surrounding manuscript text.",
                    f"panels[{index}].title",
                )
            )
        if panel.get("caption"):
            issues.append(
                _issue(
                    "P1",
                    "IN_PLOT_CAPTION",
                    "Panel captions are prohibited; use figure.caption and caption.md instead.",
                    f"panels[{index}].caption",
                )
            )
    return issues


def _source_data_requires_cjk(context: BuildContext) -> bool:
    """Inspect textual source labels as well as YAML literals before font selection."""

    for source in context.spec.get("sources", []):
        if not isinstance(source, dict) or not source.get("path"):
            continue
        path = (context.spec_path.parent / str(source["path"])).resolve()
        if not path.is_file() or path.suffix.lower() not in {".csv", ".tsv", ".txt"}:
            continue
        try:
            if contains_cjk(path.read_text(encoding="utf-8-sig")):
                return True
        except UnicodeDecodeError:
            continue
    return False


def _panel_label(panel: dict[str, Any], index: int) -> str:
    explicit = str(panel.get("label", "")).strip()
    if explicit and len(explicit) <= 4:
        return explicit
    if index < len(PANEL_LABELS):
        return PANEL_LABELS[index]
    return str(index + 1)


def _add_panel_labels(fig: Any, axes: list[Any], panels: list[dict[str, Any]], font_size: float) -> None:
    if len(panels) < 2:
        return
    fig.canvas.draw()
    for index, (axis, panel) in enumerate(zip(axes, panels)):
        position = axis.get_position()
        # These are panel identifiers, not scientific claims or panel titles.
        fig.text(
            position.x0,
            min(0.985, position.y1 + 0.012),
            _panel_label(panel, index),
            ha="left",
            va="top",
            fontsize=max(font_size, 8.0),
            fontweight="bold",
        )


def _text_bounds_issues(fig: Any) -> list[PublicationIssue]:
    """Check only canvas clipping and invalid glyph markers deterministically.

    Detailed overlap heuristics live in package QA.  Treating every touching
    tick label as an overlap here would produce unstable false positives across
    Matplotlib releases and font installations.
    """

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    canvas = fig.bbox
    issues: list[PublicationIssue] = []
    for text in fig.findobj():
        if not hasattr(text, "get_text") or not hasattr(text, "get_window_extent"):
            continue
        content = str(text.get_text() or "").strip()
        if not content or not text.get_visible():
            continue
        if "\ufffd" in content or "\u25a1" in content:
            issues.append(
                _issue("P1", "INVALID_GLYPH", f"Text contains an invalid glyph marker: {content[:40]!r}.", "render")
            )
            continue
        try:
            box = text.get_window_extent(renderer=renderer)
        except Exception:  # Matplotlib artist subclasses can reject a renderer.
            continue
        tolerance = 0.75
        if box.x0 < canvas.x0 - tolerance or box.y0 < canvas.y0 - tolerance or box.x1 > canvas.x1 + tolerance or box.y1 > canvas.y1 + tolerance:
            issues.append(
                _issue("P1", "TEXT_CLIPPED", f"Text extends outside the canvas: {content[:40]!r}.", "render")
            )
    return issues


def _dedupe_legend(handles: list[Any], labels: list[str]) -> tuple[list[Any], list[str]]:
    unique_handles: list[Any] = []
    unique_labels: list[str] = []
    seen: set[str] = set()
    for handle, label in zip(handles, labels):
        if not label or label.startswith("_") or label in seen:
            continue
        seen.add(label)
        unique_handles.append(handle)
        unique_labels.append(label)
    return unique_handles, unique_labels


def _write_rebuild_script(context: BuildContext) -> Path:
    figure_id = str(context.figure["id"])
    path = context.source_dir / f"{figure_id}.py"
    profile_arg = repr(context.profile)
    publication_arg = repr(context.publication)
    script = f'''"""Editable rebuild entry point for {figure_id}."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys


if __name__ == "__main__":
    package_dir = Path(__file__).resolve().parent.parent
    source_dir = Path(__file__).resolve().parent
    # The package keeps a local copy of the workflow runtime so this entry
    # point remains usable after the figure leaves the source checkout.
    sys.path.insert(0, str(source_dir))
    from figure_workflow.cli import main

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=package_dir.with_name(package_dir.name + "-rebuilt"),
        help="Destination for the rebuilt package; leave the audit package untouched.",
    )
    parser.add_argument("--profile", default={profile_arg})
    parser.add_argument("--draft", action="store_true", help="Do not repeat the original publication gate.")
    options = parser.parse_args()
    sys.argv = [
        "figure_package.py",
        "build",
        "--spec", str(source_dir / "rebuild.yaml"),
        "--output", str(options.output),
        "--profile", options.profile,
    ]
    if {publication_arg} and not options.draft:
        sys.argv.append("--publication")
    raise SystemExit(main())
'''
    path.write_text(script, encoding="utf-8")
    return path


def _write_quantitative_sidecars(
    context: BuildContext,
    *,
    panels: list[dict[str, Any]],
    rows: int,
    columns: int,
    shared_legend: bool,
    width_mm: float,
    height_mm: float,
    profile: Any,
    issues: list[PublicationIssue],
) -> list[Path]:
    """Record compact design intent beside every quantitative package.

    These files keep figure reasoning auditable without placing explanations,
    claims, or provenance prose inside the rendered canvas.
    """

    def yaml_string(value: Any) -> str:
        return json.dumps(str(value), ensure_ascii=False)

    review = context.spec.get("visual_review", {})
    review_status = review.get("status", "pending") if isinstance(review, dict) else "pending"
    visual_lines = [
        "# Visual Spec",
        "",
        f"- Figure: `{context.figure['id']}`",
        "- Kind/backend: `quantitative` / `matplotlib`",
        f"- Claim anchor: `{context.figure['claim_anchor_id']}`",
        f"- Profile: `{profile.name}` ({width_mm:.1f} mm x {height_mm:.1f} mm)",
        "- Palette: `okabe_ito`; use marker, line-style, hatch, or direct-label redundancy where series are compared.",
        "- Canvas text: axes, short series labels, legend, and panel identifiers only; caption remains in `caption.md`.",
        "",
        "## Panels",
        "",
    ]
    for index, panel in enumerate(panels, start=1):
        visual_lines.append(
            f"- `{panel.get('id', f'panel_{index}')}`: `{panel.get('type', 'unknown')}`"
        )
    if not panels:
        visual_lines.append("- No renderable panels were declared.")

    layout_lines = [
        "# Layout Grid",
        "",
        f"- Profile: `{profile.name}`",
        f"- Canvas: {width_mm:.1f} mm x {height_mm:.1f} mm",
        f"- Grid: {rows} row(s) x {columns} column(s)",
        f"- Shared legend: `{'yes' if shared_legend else 'no'}`",
        "",
        "| Panel | Type | Grid cell |",
        "| --- | --- | --- |",
    ]
    for index, panel in enumerate(panels):
        layout_lines.append(
            f"| `{panel.get('id', f'panel_{index + 1}')}` | `{panel.get('type', 'unknown')}` | {index // columns + 1}, {index % columns + 1} |"
        )

    sources = [source for source in context.spec.get("sources", []) if isinstance(source, dict)]
    asset_lines = ['schema_version: "2"']
    if sources:
        asset_lines.append("assets:")
        for index, source in enumerate(sources, start=1):
            asset_lines.extend(
                [
                    f"  - id: {yaml_string(f'source-{index}')}",
                    f"    source: {yaml_string(source.get('path', ''))}",
                    f"    role: {yaml_string(source.get('role', 'data'))}",
                    f"    license: {yaml_string(source.get('license', 'not supplied'))}",
                    '    purpose: "plotted data or evidence"',
                ]
            )
    else:
        asset_lines.append("assets: []")
    asset_lines.extend(
        [
            "",
            "# Plot primitives are locally generated. Source hashes are recorded in provenance.json.",
        ]
    )

    defect_lines = [
        "# Defect Log",
        "",
        f"- Visual review status: `{review_status}`",
        "- Automatic backend issues:",
        "",
    ]
    if issues:
        defect_lines.extend(f"- **{issue.severity}** `{issue.code}`: {issue.message}" for issue in issues)
    else:
        defect_lines.append("- None detected by the backend. Review the 150 DPI preview before publication.")

    sidecars = [
        (context.source_dir / "visual-spec.md", "\n".join(visual_lines) + "\n"),
        (context.source_dir / "layout-grid.md", "\n".join(layout_lines) + "\n"),
        (context.source_dir / "asset-ledger.yaml", "\n".join(asset_lines) + "\n"),
        (context.source_dir / "defect-log.md", "\n".join(defect_lines) + "\n"),
    ]
    paths: list[Path] = []
    for path, contents in sidecars:
        path.write_text(contents, encoding="utf-8")
        paths.append(path)
    return paths


def _save_exports(fig: Any, context: BuildContext) -> tuple[list[Path], list[PublicationIssue]]:
    figure_id = str(context.figure["id"])
    paths = [
        context.export_dir / f"{figure_id}.svg",
        context.export_dir / f"{figure_id}.pdf",
        context.export_dir / f"{figure_id}.png",
        context.export_dir / f"{figure_id}_preview.png",
    ]
    formats = ("svg", "pdf", "png", "png")
    dpis = (None, None, PNG_DPI, PREVIEW_DPI)
    exports: list[Path] = []
    issues: list[PublicationIssue] = []
    for path, file_format, dpi in zip(paths, formats, dpis):
        try:
            kwargs: dict[str, Any] = {"format": file_format, "facecolor": "white"}
            if dpi is not None:
                kwargs["dpi"] = dpi
            fig.savefig(path, **kwargs)
            exports.append(path)
        except Exception as exc:  # noqa: BLE001 - package QA must see a failure code.
            issues.append(_issue("P0", "EXPORT_FAILED", f"Could not export {path.name}: {exc}", str(path)))
    return exports, issues


def build(context: BuildContext) -> BuildResult:
    """Render quantitative FigureSpecs as a physical-size editable figure package."""

    matplotlib, plt = _import_matplotlib()
    issues: list[PublicationIssue] = []
    raw_panels = context.spec.get("panels", [])
    if not isinstance(raw_panels, list) or not raw_panels:
        issues.append(_issue("P0", "PANELS_MISSING", "Quantitative figures require a non-empty panels list.", "panels"))
        panels: list[dict[str, Any]] = []
    else:
        panels = []
        for index, panel in enumerate(raw_panels):
            if isinstance(panel, dict):
                panels.append(panel)
            else:
                issues.append(_issue("P0", "PANEL_INVALID", "Each panel must be a mapping.", f"panels[{index}]"))

    profile = resolve_profile(context.profile)
    issues.extend(_in_plot_text_issues(context.spec, panels))
    layout, rows, columns, shared_legend = _layout(context.spec, max(1, len(panels)), issues)
    requested_width = layout.get("width_mm")
    if requested_width is not None:
        try:
            if abs(float(requested_width) - profile.width_mm) > 0.5:
                issues.append(
                    _issue(
                        "P1",
                        "PROFILE_WIDTH_OVERRIDE_REJECTED",
                        f"{context.profile} fixes final width at {profile.width_mm:g} mm; use another profile instead.",
                        "layout.width_mm",
                    )
                )
        except (TypeError, ValueError):
            issues.append(_issue("P0", "WIDTH_INVALID", "layout.width_mm must be numeric.", "layout.width_mm"))
    width_mm, height_mm, height_overflow = profile_dimensions(
        profile,
        rows=rows,
        requested_height_mm=_requested_height(layout, issues),
        shared_legend=shared_legend,
    )
    if height_overflow:
        issues.append(
            _issue(
                "P1",
                "HEIGHT_EXCEEDS_LIMIT",
                f"Requested final height exceeds the {MAX_HEIGHT_MM:g} mm publication limit.",
                "layout.height_mm",
            )
        )

    cjk_required = spec_requires_cjk(context.spec, profile) or _source_data_requires_cjk(context)
    cjk_font = resolve_cjk_font() if cjk_required else None
    if cjk_required and not cjk_font:
        issues.append(
            _issue(
                "P1",
                "CJK_FONT_MISSING",
                "A CJK label was requested but no supported CJK font is installed.",
                "font",
            )
        )
    context.source_dir.mkdir(parents=True, exist_ok=True)
    context.export_dir.mkdir(parents=True, exist_ok=True)
    source_script = _write_rebuild_script(context)
    fig = None
    exports: list[Path] = []
    glyph_warnings: list[str] = []
    try:
        with warnings.catch_warnings(record=True) as render_warnings:
            warnings.simplefilter("always")
            with matplotlib.rc_context(build_rcparams(profile, cjk_font)):
                fig, grid = plt.subplots(
                    rows,
                    columns,
                    figsize=(mm_to_inches(width_mm), mm_to_inches(height_mm)),
                    squeeze=False,
                    layout="constrained",
                )
                flat_axes = list(grid.flat)
                all_handles: list[Any] = []
                all_labels: list[str] = []
                seed_root = int(sha256(str(context.figure["id"]).encode("utf-8")).hexdigest()[:8], 16)
                for index, axis in enumerate(flat_axes):
                    if index >= len(panels):
                        axis.set_axis_off()
                        continue
                    rendered = draw_panel(
                        axis,
                        panels[index],
                        base_dir=context.spec_path.parent,
                        shared_legend=shared_legend,
                        panel_index=index,
                        seed=seed_root + index,
                    )
                    issues.extend(rendered.issues)
                    all_handles.extend(rendered.handles)
                    all_labels.extend(rendered.labels)
                _add_panel_labels(fig, flat_axes[: len(panels)], panels, profile.font_size)
                if shared_legend:
                    handles, labels = _dedupe_legend(all_handles, all_labels)
                    if handles:
                        try:
                            fig.legend(
                                handles,
                                labels,
                                loc="outside lower center",
                                ncols=min(len(labels), int(layout.get("legend_columns", 4))),
                            )
                        except (TypeError, ValueError):
                            fig.legend(
                                handles,
                                labels,
                                loc="lower center",
                                bbox_to_anchor=(0.5, 0.01),
                                ncol=min(len(labels), int(layout.get("legend_columns", 4))),
                            )
                issues.extend(_text_bounds_issues(fig))
                exports, export_issues = _save_exports(fig, context)
                issues.extend(export_issues)
            glyph_warnings = [
                str(item.message)
                for item in render_warnings
                if "glyph" in str(item.message).lower() or "font" in str(item.message).lower()
            ]
    except Exception as exc:  # noqa: BLE001 - errors become auditable P0 results.
        issues.append(_issue("P0", "MATPLOTLIB_RENDER_FAILED", f"Matplotlib rendering failed: {exc}", "render"))
    finally:
        if fig is not None:
            plt.close(fig)

    svg_path = context.export_dir / f"{context.figure['id']}.svg"
    pdf_path = context.export_dir / f"{context.figure['id']}.pdf"
    editable_sources = [source_script]
    if svg_path in exports:
        editable_sources.append(svg_path)
    if pdf_path in exports:
        editable_sources.append(pdf_path)
    metadata = {
        "renderer": "matplotlib",
        "profile": profile.as_dict(),
        "physical_size_mm": {"width": width_mm, "height": height_mm},
        "dpi": {"png": PNG_DPI, "preview": PREVIEW_DPI},
        "font": {
            "cjk_required": cjk_required,
            "cjk_font": cjk_font,
            "glyph_warnings": glyph_warnings,
        },
        "layout": {"rows": rows, "columns": columns, "shared_legend": shared_legend},
        "panel_types": [str(panel.get("type", "")) for panel in panels],
        "caption_external": True,
        "visual_review": context.spec.get("visual_review", {"status": "pending"}),
        "accessibility": {
            "palette": "okabe_ito",
            "non_colour_cues": any(
                str(panel.get("type", "")).lower().replace("-", "_")
                in {"grouped_bar", "benchmark", "trend", "scatter", "scatter_regression", "dot_summary", "ablation"}
                for panel in panels
            ),
        },
    }
    sidecars = _write_quantitative_sidecars(
        context,
        panels=panels,
        rows=rows,
        columns=columns,
        shared_legend=shared_legend,
        width_mm=width_mm,
        height_mm=height_mm,
        profile=profile,
        issues=issues,
    )
    metadata["sidecars"] = [path.relative_to(context.output_dir).as_posix() for path in sidecars]
    return BuildResult(
        backend="matplotlib",
        editable_sources=editable_sources,
        exports=exports,
        metadata=metadata,
        issues=issues,
    )
