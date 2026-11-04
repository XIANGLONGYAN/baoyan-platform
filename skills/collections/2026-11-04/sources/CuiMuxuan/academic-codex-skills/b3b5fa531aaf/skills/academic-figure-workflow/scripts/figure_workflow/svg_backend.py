"""Editable SVG backend for mechanisms and conceptual academic diagrams."""

from __future__ import annotations

from .contract import BuildContext, BuildResult
from .diagram_common import (
    backend_metadata,
    build_diagram_model,
    copy_svg_export,
    render_matplotlib_exports,
    safe_stem,
    write_sidecars,
    write_svg,
)


def build(context: BuildContext) -> BuildResult:
    """Build an editable SVG source plus reproducible review exports."""

    model = build_diagram_model(context)
    source_path = context.source_dir / f"{safe_stem(model.figure_id)}.svg"
    write_svg(model, source_path)
    svg_export = copy_svg_export(source_path, context.export_dir, model.figure_id)
    raster_exports, export_issues = render_matplotlib_exports(model, context.export_dir, publication=context.publication)
    issues = [*model.issues, *export_issues]
    sidecars = write_sidecars(context, model, issues, backend="svg")
    metadata = backend_metadata(model, sidecars, context)
    metadata["editable_format"] = "svg-text"
    return BuildResult(
        backend="svg",
        editable_sources=[source_path],
        exports=[svg_export, *raster_exports],
        metadata=metadata,
        issues=issues,
    )
