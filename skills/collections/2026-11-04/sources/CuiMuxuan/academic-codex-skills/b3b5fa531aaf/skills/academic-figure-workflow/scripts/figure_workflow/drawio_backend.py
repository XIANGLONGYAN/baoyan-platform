"""Uncompressed Draw.io backend for workflow and architecture diagrams."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from .contract import BuildContext, BuildResult
from .diagram_common import (
    DiagramModel,
    FlowTheme,
    FLOW_THEME,
    backend_metadata,
    build_diagram_model,
    colours_for,
    _node_lines,
    _architecture_text_blocks,
    render_matplotlib_exports,
    safe_stem,
    write_sidecars,
    write_svg,
)
from .text_markup import to_drawio_html


PX_PER_MM = 96.0 / 25.4


def _px(value: float) -> str:
    """Serialize structural Draw.io coordinates as integer pixels.

    Draw.io stores geometry in CSS pixels rather than millimetres. Rounding
    the deterministic 5 mm source grid to integer pixels keeps the editable
    XML hand-editable and avoids noisy values such as ``37.80`` while the
    canonical millimetre coordinates remain available in ``layout-grid.md``.
    """

    return str(int(value * PX_PER_MM + 0.5))


def _style(parts: dict[str, str | int | float | bool]) -> str:
    return ";".join(f"{key}={str(value).lower() if isinstance(value, bool) else value}" for key, value in parts.items()) + ";"


def _geometry(parent: ET.Element, x: float, y: float, width: float, height: float, **attrs: str) -> None:
    values = {
        "x": _px(x),
        "y": _px(y),
        "width": _px(width),
        "height": _px(height),
        "as": "geometry",
        **attrs,
    }
    ET.SubElement(parent, "mxGeometry", values)


def _drawio_shape(node_shape: str) -> str:
    return {
        "data": "shape=cylinder;boundedLbl=1;",
        "document": "shape=document;boundedLbl=1;",
        "decision": "shape=rhombus;",
        "note": "shape=note;",
        "container": "swimlane;horizontal=1;container=1;startSize=22;collapsible=0;",
        "swimlane": "swimlane;horizontal=1;",
        "start": "ellipse;whiteSpace=wrap;",
        "end": "ellipse;whiteSpace=wrap;",
        "terminator": "rounded=1;",
    }.get(node_shape, "rounded=1;")


def _value(item: Any, *names: str, default: Any = None) -> Any:
    """Read a v2 model field from either a dataclass-like object or mapping.

    The layout agent may add fields to DiagramNode/DiagramEdge without making
    the renderer depend on a particular dataclass revision.  This helper also
    lets old v1 models continue to render with their original defaults.
    """

    for name in names:
        if isinstance(item, dict):
            if name in item and item[name] is not None:
                return item[name]
        else:
            candidate = getattr(item, name, None)
            if candidate is not None:
                return candidate
    return default


def _number(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _text(value: Any, fallback: str = "") -> str:
    if value is None:
        return fallback
    return str(value)


def _object_id(item: Any, fallback: str) -> str:
    return safe_stem(_text(_value(item, "id", "key", "name", default=fallback), fallback))


def _normalise_port(value: Any) -> str | None:
    if value is None:
        return None
    aliases = {
        "n": "top",
        "north": "top",
        "e": "right",
        "east": "right",
        "s": "bottom",
        "south": "bottom",
        "w": "left",
        "west": "left",
    }
    requested = _text(value).strip().lower()
    return aliases.get(requested, requested) if requested in {"top", "right", "bottom", "left", *aliases} else None


def _port_fractions(port: str | None, *, source: bool) -> tuple[float, float] | None:
    if port == "top":
        return (0.5, 0.0)
    if port == "right":
        return (1.0, 0.5)
    if port == "bottom":
        return (0.5, 1.0)
    if port == "left":
        return (0.0, 0.5)
    return None


def _point(value: Any) -> tuple[float, float] | None:
    if isinstance(value, dict):
        if "point" in value:
            return _point(value["point"])
        if "x" in value and "y" in value:
            return (_number(value["x"]), _number(value["y"]))
        return None
    if isinstance(value, (tuple, list)) and len(value) >= 2:
        return (_number(value[0]), _number(value[1]))
    x = _value(value, "x", default=None)
    y = _value(value, "y", default=None)
    if x is None or y is None:
        return None
    return (_number(x), _number(y))


def _points(value: Any) -> list[tuple[float, float]]:
    if isinstance(value, dict):
        value = _value(value, "points", "waypoints", "route", default=[])
    if isinstance(value, str) or value is None:
        return []
    if isinstance(value, (tuple, list)):
        result: list[tuple[float, float]] = []
        for item in value:
            candidate = _point(item)
            if candidate is not None:
                result.append(candidate)
        return result
    candidate = _point(value)
    return [candidate] if candidate else []


def _box(node: Any) -> tuple[float, float, float, float]:
    return (
        _number(_value(node, "x", default=0.0)),
        _number(_value(node, "y", default=0.0)),
        _number(_value(node, "width", "width_mm", default=0.0)),
        _number(_value(node, "height", "height_mm", default=0.0)),
    )


def _centre(node: Any) -> tuple[float, float]:
    x, y, width, height = _box(node)
    return (x + width / 2, y + height / 2)


def _anchor(node: Any, port: str | None, *, fallback: tuple[float, float] | None = None) -> tuple[float, float]:
    x, y, width, height = _box(node)
    fraction = _port_fractions(port, source=True)
    if fraction is not None:
        return (x + width * fraction[0], y + height * fraction[1])
    return fallback or _centre(node)


def _infer_ports(source: Any, target: Any) -> tuple[str | None, str | None]:
    sx, sy = _centre(source)
    tx, ty = _centre(target)
    dx, dy = tx - sx, ty - sy
    if abs(dx) >= abs(dy):
        return ("right", "left") if dx >= 0 else ("left", "right")
    return ("bottom", "top") if dy >= 0 else ("top", "bottom")


def _container_items(model: DiagramModel) -> list[Any]:
    """Return declared groups and optional v2 ``lanes`` in stable order."""

    result: list[Any] = []
    seen: set[str] = set()
    for collection_name in ("groups", "lanes", "containers"):
        collection = _value(model, collection_name, default=[]) or []
        if isinstance(collection, dict):
            collection = [{"id": key, **item} for key, item in collection.items() if isinstance(item, dict)]
        for index, item in enumerate(collection):
            identifier = _object_id(item, f"container_{index + 1}")
            if identifier in seen:
                continue
            seen.add(identifier)
            result.append(item)
    return result


def _topology(model: DiagramModel) -> str:
    layout = _value(model, "layout", default={})
    return _text(_value(model, "topology", default=_value(layout, "topology", default=""))).strip().lower()


def _container_is_lane(container: Any, model: DiagramModel, node_parent_ids: set[str]) -> bool:
    explicit = _value(container, "is_lane", "lane", "swimlane", default=None)
    if isinstance(explicit, str):
        explicit = bool(explicit.strip())
    return bool(explicit) or _topology(model) == "swimlane"


def _container_cell_id(container: Any, model: DiagramModel, node_parent_ids: set[str]) -> str:
    identifier = _object_id(container, "container")
    return f"lane_{identifier}" if _container_is_lane(container, model, node_parent_ids) else f"group_{identifier}"


def _node_parent(node: Any, model: DiagramModel, container_ids: dict[str, Any]) -> tuple[str, Any | None]:
    candidate = _value(node, "parent_id", "parent", "lane", "group", "container", default="")
    if candidate is not None and not isinstance(candidate, (str, int, float)):
        candidate = _value(candidate, "id", "key", "name", default="")
    raw = _text(candidate).strip()
    if not raw:
        return "1", None
    identifier = safe_stem(raw)
    for key in (raw, identifier, f"group_{identifier}", f"lane_{identifier}"):
        if key in container_ids:
            return container_ids[key], container_ids.get(f"__object__:{key}")
    return "1", None


def _node_value(node: Any, model: DiagramModel) -> str:
    value = _text(_value(node, "label", "value", "name", default="")).replace("\r", "")
    if model.kind == "architecture":
        blocks = _architecture_text_blocks(node, model.label_size_pt)
        parts: list[str] = []
        for index, (lines, _, weight) in enumerate(blocks):
            content = "<br>".join(to_drawio_html(line) for line in lines)
            if index == 0 or weight == "600":
                content = f"<b>{content}</b>"
            elif _text(_value(node, "tensor_shape", default="")).strip() and any(
                line in _text(_value(node, "tensor_shape", default="")) for line in lines
            ):
                content = f"<font color='#52606D'>{content}</font>"
            parts.append(content)
        return "<br>".join(parts)
    if hasattr(node, "width") and hasattr(node, "label"):
        return "<br>".join(to_drawio_html(line) for line in _node_lines(node, model.label_size_pt))
    return "<br>".join(to_drawio_html(line) for line in value.splitlines() or [value])


def _node_style(node: Any, model: DiagramModel, font_family: str) -> str:
    role = _text(_value(node, "role", default="core"))
    theme = _value(model, "theme", default=FLOW_THEME)
    if not isinstance(theme, FlowTheme):
        theme = FLOW_THEME
    fill, stroke = colours_for(role, theme)
    emphasis_value = _value(node, "emphasis", "highlight", default=False)
    emphasis = (
        emphasis_value
        if not isinstance(emphasis_value, str)
        else emphasis_value.strip().lower() not in {"", "0", "false", "none", "normal"}
    )
    emphasis_name = _text(emphasis_value).strip().lower() if isinstance(emphasis_value, str) else ""
    if emphasis_name in {"primary", "hero", "focus"}:
        fill = stroke
        font_color = theme.canvas
    elif emphasis_name in {"terminal", "output", "input"}:
        fill = theme.canvas
        font_color = theme.ink
    else:
        font_color = theme.ink
    shape_style = _drawio_shape(_text(_value(node, "shape", "type", default="process")).lower())
    return shape_style + _style(
        {
            "whiteSpace": "wrap",
            "html": 1,
            "fillColor": fill,
            "strokeColor": stroke,
            "strokeWidth": 2 if emphasis else max(1, round(theme.node_stroke_width)),
            "fontColor": font_color,
            "fontFamily": font_family,
            "fontSize": max(8, round(model.label_size_pt)),
            "fontStyle": 1 if emphasis else 0,
            "align": "center",
            "verticalAlign": "middle",
            "spacing": 7 if getattr(model, "style_name", "") == "editorial" else 5,
            "shadow": 0,
            "gradientColor": "none",
            "arcSize": 12 if getattr(model, "style_name", "") == "editorial" else 8,
        }
    )


def _edge_kind(edge: Any) -> str:
    return _text(_value(edge, "kind", "relationship", default="success")).strip().lower() or "success"


def _edge_style(
    edge: Any,
    source_port: str | None,
    target_port: str | None,
    model: DiagramModel,
    font_family: str,
    source_fraction: tuple[float, float] | None = None,
    target_fraction: tuple[float, float] | None = None,
) -> str:
    kind = _edge_kind(edge)
    feedback = bool(_value(edge, "feedback", default=False)) or kind in {"feedback", "skip", "residual"} or _text(_value(edge, "route", default="")).lower() == "feedback"
    dashed = bool(_value(edge, "dashed", "optional", "asynchronous", default=False)) or kind in {"optional", "failure", "feedback", "evidence", "annotation", "skip", "residual"}
    theme = _value(model, "theme", default=FLOW_THEME)
    if not isinstance(theme, FlowTheme):
        theme = FLOW_THEME
    colour = {
        "failure": theme.failure,
        "data": theme.data,
        "control": theme.control,
        "feedback": theme.feedback,
        "evidence": theme.feedback,
        "annotation": theme.feedback,
        "skip": theme.feedback,
        "residual": theme.feedback,
        "attention": theme.control,
        "tensor": theme.data,
        "optional": theme.muted,
    }.get(kind, theme.flow)
    arrow = "open" if feedback else "classic" if kind in {"data", "tensor", "attention"} else "block"
    style: dict[str, str | int | float | bool] = {
        "edgeStyle": "orthogonalEdgeStyle",
        "rounded": 0,
        "orthogonalLoop": 1,
        "jettySize": "auto",
        "html": 1,
        "endArrow": arrow,
        "endFill": 0 if feedback else 1,
        "strokeColor": colour,
        "strokeWidth": max(1.0, theme.edge_width * 1.5) if feedback else max(1.0, theme.edge_width * 1.25),
        "fontColor": theme.label,
        "fontFamily": font_family,
        "fontSize": max(8, round(model.label_size_pt - 1)),
        "labelBackgroundColor": theme.backplate,
        "dashed": 1 if dashed else 0,
        "dashPattern": "4 3" if feedback else "3 2" if dashed else "",
        "exitPerimeter": 1,
        "entryPerimeter": 1,
    }
    source_fraction = source_fraction or _port_fractions(source_port, source=True)
    target_fraction = target_fraction or _port_fractions(target_port, source=False)
    if source_fraction is not None:
        style.update({"exitX": source_fraction[0], "exitY": source_fraction[1]})
    if target_fraction is not None:
        style.update({"entryX": target_fraction[0], "entryY": target_fraction[1]})
    return _style(style)


def _route_geometry(edge: Any) -> Any | None:
    return _value(edge, "route_geometry", "geometry", "resolved_route", default=None)


def _polyline_midpoint(points: list[tuple[float, float]]) -> tuple[float, float]:
    if not points:
        return (0.0, 0.0)
    if len(points) == 1:
        return points[0]
    distances = []
    total = 0.0
    for first, second in zip(points, points[1:]):
        distance = abs(second[0] - first[0]) + abs(second[1] - first[1])
        distances.append(distance)
        total += distance
    if total <= 0:
        return points[len(points) // 2]
    target = total / 2
    walked = 0.0
    for index, distance in enumerate(distances):
        if walked + distance >= target:
            ratio = (target - walked) / distance if distance else 0.0
            first, second = points[index], points[index + 1]
            return (first[0] + (second[0] - first[0]) * ratio, first[1] + (second[1] - first[1]) * ratio)
        walked += distance
    return points[-1]


def _fallback_route(source: Any, target: Any, source_port: str | None, target_port: str | None, feedback: bool) -> list[tuple[float, float]]:
    start = _anchor(source, source_port)
    end = _anchor(target, target_port)
    sx, sy = start
    tx, ty = end
    if feedback:
        x1, _, sw, _ = _box(source)
        x2, _, _, _ = _box(target)
        corridor = min(x1, x2) - max(5.0, min(sw, 10.0))
        return [(corridor, sy), (corridor, ty)]
    if abs(tx - sx) >= abs(ty - sy):
        mid = (sx + tx) / 2
        return [(mid, sy), (mid, ty)] if abs(ty - sy) > 0.25 else []
    mid = (sy + ty) / 2
    return [(sx, mid), (tx, mid)] if abs(tx - sx) > 0.25 else []


def _clean_route(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop duplicate and collinear bends before serialising mxGeometry."""

    result: list[tuple[float, float]] = []
    for point in points:
        if not result or abs(point[0] - result[-1][0]) > 0.01 or abs(point[1] - result[-1][1]) > 0.01:
            result.append(point)
    index = 1
    while index < len(result) - 1:
        first, current, last = result[index - 1], result[index], result[index + 1]
        if (abs(first[0] - current[0]) < 0.01 and abs(current[0] - last[0]) < 0.01) or (
            abs(first[1] - current[1]) < 0.01 and abs(current[1] - last[1]) < 0.01
        ):
            result.pop(index)
        else:
            index += 1
    return result


def _on_perimeter(point: tuple[float, float], node: Any, *, tolerance: float = 0.75) -> bool:
    x, y, width, height = _box(node)
    px, py = point
    within_x = x - tolerance <= px <= x + width + tolerance
    within_y = y - tolerance <= py <= y + height + tolerance
    return within_x and within_y and (
        abs(px - x) <= tolerance
        or abs(px - (x + width)) <= tolerance
        or abs(py - y) <= tolerance
        or abs(py - (y + height)) <= tolerance
    )


def _endpoint_fraction(node: Any, point: tuple[float, float], fallback_port: str | None) -> tuple[float, float]:
    """Convert a shared route endpoint to Draw.io ``entry``/``exit`` ratios."""

    x, y, width, height = _box(node)
    default = _port_fractions(fallback_port, source=True) or (0.5, 0.5)
    if width <= 0 or height <= 0 or not _on_perimeter(point, node):
        return default
    return (
        min(1.0, max(0.0, (point[0] - x) / width)),
        min(1.0, max(0.0, (point[1] - y) / height)),
    )


def _edge_route(
    edge: Any,
    source: Any,
    target: Any,
    source_port: str | None,
    target_port: str | None,
    route_geometry: Any | None = None,
) -> tuple[list[tuple[float, float]], tuple[float, float], tuple[float, float]]:
    feedback = bool(_value(edge, "feedback", default=False)) or _edge_kind(edge) == "feedback" or _text(_value(edge, "route", default="")).lower() == "feedback"
    raw = _value(edge, "points", "waypoints", "route_points", default=None)
    if not raw:
        raw = _value(route_geometry or _route_geometry(edge), "points", "waypoints", default=[])
    route = _points(raw)
    start = _anchor(source, source_port)
    end = _anchor(target, target_port)
    # LayoutResult routes include endpoint port coordinates.  Preserve their
    # fractional side slots in Draw.io, while hand-authored waypoints remain
    # internal bends and continue to use the requested/inferred port centre.
    if len(route) >= 2 and _on_perimeter(route[0], source):
        start = route.pop(0)
    if len(route) >= 1 and _on_perimeter(route[-1], target):
        end = route.pop()
    if not route:
        route = _fallback_route(source, target, source_port, target_port, feedback)
    # Accept either full polyline geometry or only internal waypoints.  Draw.io
    # expects intermediate points in the geometry Array; explicit ports carry
    # the endpoints, so remove near-duplicate endpoint points.
    if route and abs(route[0][0] - start[0]) + abs(route[0][1] - start[1]) < 0.75:
        route = route[1:]
    if route and abs(route[-1][0] - end[0]) + abs(route[-1][1] - end[1]) < 0.75:
        route = route[:-1]
    return _clean_route(route), start, end


def _label_position(edge: Any, polyline: list[tuple[float, float]], route_geometry: Any | None = None) -> tuple[float, float] | None:
    position = _value(edge, "label_position", "label_point", "label_xy", default=None)
    route_geometry = route_geometry or _route_geometry(edge)
    if position is None:
        position = _value(route_geometry, "label_anchor", "label_position", default=None)
    parsed = _point(position)
    if parsed is None:
        parsed = _polyline_midpoint(polyline) if position is not None or polyline else None
    offset = _point(_value(edge, "label_offset", default=_value(route_geometry, "label_offset", default=None)))
    if parsed is not None and offset is not None:
        return (parsed[0] + offset[0], parsed[1] + offset[1])
    return parsed


def _resolved_model_route(model: DiagramModel, edge: Any, index: int) -> Any | None:
    """Return a model-level route when geometry is not attached to an edge.

    The layout module exposes a renderer-neutral ``routes`` collection.  Some
    callers materialise that result onto each DiagramEdge, while others retain
    it only at model level; supporting both preserves a single geometry source.
    """

    attached = _route_geometry(edge)
    if attached is not None:
        return attached
    routes = _value(model, "routes", default=[]) or []
    edge_id = _text(_value(edge, "id", default="")).strip()
    if edge_id:
        for route in routes:
            if _text(_value(route, "edge_id", "id", default="")) == edge_id:
                return route
    if index - 1 < len(routes):
        candidate = routes[index - 1]
        if (
            _text(_value(candidate, "source", default="")) == _text(_value(edge, "source", default=""))
            and _text(_value(candidate, "target", default="")) == _text(_value(edge, "target", default=""))
        ):
            return candidate
    source = _text(_value(edge, "source", default=""))
    target = _text(_value(edge, "target", default=""))
    matches = [route for route in routes if _text(_value(route, "source", default="")) == source and _text(_value(route, "target", default="")) == target]
    return matches[0] if len(matches) == 1 else None


def _append_edge_geometry(cell: ET.Element, route: list[tuple[float, float]], label_position: tuple[float, float] | None, polyline: list[tuple[float, float]]) -> None:
    geometry = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
    # Preserve an auditable route point even when the shared geometry is a
    # straight orthogonal segment; otherwise the Draw.io editor can silently
    # replace it with an implementation-defined connection.
    route_points = list(route)
    if not route_points and len(polyline) >= 2:
        route_points = [_polyline_midpoint(polyline)]
    points = ET.SubElement(geometry, "Array", {"as": "points"})
    for x, y in route_points:
        ET.SubElement(points, "mxPoint", {"x": _px(x), "y": _px(y)})
    if label_position is not None:
        midpoint = _polyline_midpoint(polyline)
        ET.SubElement(
            geometry,
            "mxPoint",
            {
                "x": _px(label_position[0] - midpoint[0]),
                "y": _px(label_position[1] - midpoint[1]),
                "as": "offset",
            },
        )


def write_drawio(model: DiagramModel, path: Path) -> None:
    """Write a readable, uncompressed mxfile that Draw.io Desktop can edit."""

    theme = _value(model, "theme", default=FLOW_THEME)
    if not isinstance(theme, FlowTheme):
        theme = FLOW_THEME
    root = ET.Element(
        "mxfile",
        {
            "host": "app.diagrams.net",
            "agent": "academic-codex-skills",
            "version": "24.7.17",
            "type": "device",
        },
    )
    diagram = ET.SubElement(root, "diagram", {"id": safe_stem(model.figure_id), "name": model.page_name})
    graph = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": "0",
            "dy": "0",
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": _px(model.width_mm),
            "pageHeight": _px(model.height_mm),
            "background": theme.canvas,
            "data-topology": model.topology,
            "data-direction": model.direction,
            "data-theme": getattr(model, "style_name", theme.name),
            "math": "0",
            "shadow": "0",
            "data-coordinate-unit": "px",
            "data-structural-grid-mm": f"{getattr(model, 'grid_mm', 0.0):g}",
        },
    )
    cells = ET.SubElement(graph, "root")
    ET.SubElement(cells, "mxCell", {"id": "0"})
    ET.SubElement(cells, "mxCell", {"id": "1", "parent": "0"})
    font_family = model.font_family.split(",", 1)[0].strip().strip('"') or "Arial"

    # Build a lookup that accepts either the logical lane id (``analysis``)
    # or the serialized cell id (``lane_analysis``/``group_analysis``).
    containers = _container_items(model)
    parent_candidates: set[str] = set()
    for node in model.nodes:
        candidate = _value(node, "parent_id", "parent", "lane", "group", "container", default="")
        if candidate:
            parent_candidates.add(safe_stem(_text(_value(candidate, "id", default=candidate))))
    container_ids: dict[str, Any] = {}
    for container in containers:
        identifier = _object_id(container, "container")
        cell_id = _container_cell_id(container, model, parent_candidates)
        aliases = (identifier, cell_id, f"group_{identifier}", f"lane_{identifier}")
        for alias in aliases:
            container_ids[alias] = cell_id
            container_ids[f"__object__:{alias}"] = container

    for container in containers:
        identifier = _object_id(container, "container")
        cell_id = _container_cell_id(container, model, parent_candidates)
        theme = _value(model, "theme", default=FLOW_THEME)
        if not isinstance(theme, FlowTheme):
            theme = FLOW_THEME
        fill, stroke = colours_for(_text(_value(container, "role", default="note")), theme)
        is_lane = _container_is_lane(container, model, parent_candidates)
        if is_lane and getattr(model, "style_name", "") == "editorial":
            fill, stroke = theme.lane_fill, theme.lane_stroke
        style = ("swimlane;" if is_lane else "") + _style(
            {
                "rounded": 0 if is_lane else 1,
                "container": 1,
                "horizontal": 1,
                "startSize": 22 if is_lane else 0,
                "whiteSpace": "wrap",
                "html": 1,
                "fillColor": fill,
                "fillOpacity": 38 if is_lane and getattr(model, "style_name", "") == "editorial" else 22 if is_lane else 28 if getattr(model, "style_name", "") == "editorial" else 35,
                "strokeColor": stroke,
                "dashed": 1 if not is_lane else 0,
                "dashPattern": "2 2" if not is_lane else "",
                "fontColor": theme.muted,
                "fontFamily": font_family,
                "fontSize": max(8, round(model.label_size_pt - 1)),
                "fontStyle": 1,
                "verticalAlign": "top",
                "spacingTop": 9 if getattr(model, "style_name", "") == "editorial" else 7,
                "spacingLeft": 10 if getattr(model, "style_name", "") == "editorial" else 8,
                "shadow": 0,
            }
        )
        attributes = {
            "id": cell_id,
            "value": _text(_value(container, "label", "value", "name", default=identifier)),
            "style": style,
            "vertex": "1",
            "parent": "1",
            "data-container-kind": "lane" if is_lane else "group",
        }
        cell = ET.SubElement(cells, "mxCell", attributes)
        x, y, width, height = _box(container)
        _geometry(cell, x, y, width, height)

    node_cells: dict[str, ET.Element] = {}
    node_parent_info: dict[str, tuple[str, Any | None]] = {}
    for node in model.nodes:
        node_id = _object_id(node, "node")
        parent_id, parent_container = _node_parent(node, model, container_ids)
        node_parent_info[node_id] = (parent_id, parent_container)
        attributes = {
            "id": f"node_{node_id}",
            "value": _node_value(node, model),
            "style": _node_style(node, model, font_family),
            "vertex": "1",
            "parent": parent_id,
            "data-node-id": node_id,
            "data-role": _text(_value(node, "role", default="core")),
            "data-node-shape": _text(_value(node, "shape", "type", default="process")),
            "data-lane": _text(_value(node, "lane", "group", "parent_id", default="")),
        }
        cell = ET.SubElement(cells, "mxCell", attributes)
        node_cells[node_id] = cell
        x, y, width, height = _box(node)
        if parent_container is not None:
            px, py, _, _ = _box(parent_container)
            x -= px
            y -= py
        _geometry(cell, x, y, width, height)

    node_index = {_object_id(node, "node"): node for node in model.nodes}
    for index, edge in enumerate(model.edges, start=1):
        source_ref = _value(edge, "source", "from", default="")
        target_ref = _value(edge, "target", "to", default="")
        source_id = safe_stem(_text(_value(source_ref, "id", "key", "name", default=source_ref)))
        target_id = safe_stem(_text(_value(target_ref, "id", "key", "name", default=target_ref)))
        source_node = node_index.get(source_id)
        target_node = node_index.get(target_id)
        if source_node is None or target_node is None:
            # The model validator normally catches this.  Keep the writer
            # deterministic if a caller constructs a partial model directly.
            continue
        inferred_source, inferred_target = _infer_ports(source_node, target_node)
        route_geometry = _resolved_model_route(model, edge, index)
        source_port = (
            _normalise_port(_value(edge, "source_port", "exit_port", default=None))
            or _normalise_port(_value(route_geometry, "source_port", "exit_port", default=None))
            or inferred_source
        )
        target_port = (
            _normalise_port(_value(edge, "target_port", "entry_port", default=None))
            or _normalise_port(_value(route_geometry, "target_port", "entry_port", default=None))
            or inferred_target
        )
        route, start, end = _edge_route(edge, source_node, target_node, source_port, target_port, route_geometry)
        polyline = [start, *route, end]
        label_position = _label_position(edge, polyline, route_geometry)
        label = _text(_value(edge, "label", "value", "condition", "relationship", default=""))
        route_name = _text(_value(edge, "route", default="auto"))
        source_fraction = _endpoint_fraction(source_node, start, source_port)
        target_fraction = _endpoint_fraction(target_node, end, target_port)
        edge_attributes = {
            "id": f"edge_{index}",
            "value": "<br>".join(to_drawio_html(line) for line in label.splitlines() or [label]),
            "style": _edge_style(edge, source_port, target_port, model, font_family, source_fraction, target_fraction),
            "edge": "1",
            "parent": "1",
            "source": f"node_{source_id}",
            "target": f"node_{target_id}",
            "data-edge-id": _text(_value(edge, "id", default=f"edge_{index}")) or f"edge_{index}",
            "data-kind": _edge_kind(edge),
            "data-route": route_name,
            "data-corridor": _text(_value(route_geometry, "corridor", default=_value(edge, "corridor", default=""))),
            "data-feedback": "1" if bool(_value(edge, "feedback", default=False)) else "0",
            "data-source-port": source_port or "",
            "data-target-port": target_port or "",
        }
        cell = ET.SubElement(cells, "mxCell", edge_attributes)
        _append_edge_geometry(cell, route, label_position, polyline)

    path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def build(context: BuildContext) -> BuildResult:
    """Build an editable Draw.io source and an SVG/PDF/PNG review packet."""

    model = build_diagram_model(context)
    stem = safe_stem(model.figure_id)
    source_path = context.source_dir / f"{stem}.drawio"
    svg_export = context.export_dir / f"{stem}.svg"
    write_drawio(model, source_path)
    write_svg(model, svg_export)
    raster_exports, export_issues = render_matplotlib_exports(model, context.export_dir, publication=context.publication)
    issues = [*model.issues, *export_issues]
    sidecars = write_sidecars(context, model, issues, backend="drawio")
    metadata = backend_metadata(model, sidecars, context)
    metadata["editable_format"] = "drawio-uncompressed-mxfile"
    metadata["drawio_page_name"] = model.page_name
    return BuildResult(
        backend="drawio",
        editable_sources=[source_path],
        exports=[svg_export, *raster_exports],
        metadata=metadata,
        issues=issues,
    )
