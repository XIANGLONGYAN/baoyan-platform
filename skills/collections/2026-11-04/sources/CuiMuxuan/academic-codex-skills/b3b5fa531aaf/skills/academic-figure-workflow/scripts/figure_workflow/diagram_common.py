"""Shared, dependency-light building blocks for publication diagram backends.

The SVG and Draw.io renderers deliberately share a layout model so an editable
source and its review exports describe the same scientific structure.  The
module does not interpret scientific claims: nodes and edges must be supplied
by the FigureSpec and are only laid out, checked, and rendered here.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import html
import math
from pathlib import Path
import re
import shutil
import textwrap
from typing import Any, Iterable
import xml.etree.ElementTree as ET

from .contract import BuildContext, PublicationIssue
from .architecture_layout import architecture_layout_defaults, normalize_architecture_records
from .diagram_layout import LayoutEdge, LayoutNode, LayoutOptions, Point, layout_diagram, snap_geometry_value
from .text_markup import svg_runs
from .style_profiles import MAX_HEIGHT_MM, contains_cjk, mm_to_inches, resolve_cjk_font, resolve_profile


ROLE_COLOURS: dict[str, tuple[str, str]] = {
    "external": ("#F0F3F6", "#617080"),
    "core": ("#DCEAF7", "#3973A8"),
    "data": ("#E7F3EB", "#3F8556"),
    "model": ("#F5E8F1", "#9D4F86"),
    "interface": ("#FFF3D9", "#A56A15"),
    "risk": ("#FCE8E6", "#B54A42"),
    "note": ("#F6F7F9", "#7B8794"),
}

ROLE_ALIASES = {
    "actor": "external",
    "input": "external",
    "output": "external",
    "service": "core",
    "module": "core",
    "process": "core",
    "storage": "data",
    "database": "data",
    "document": "data",
    "algorithm": "model",
    "decision": "risk",
    "exception": "risk",
    "annotation": "note",
}

DEFAULT_NODE_BUDGET = {
    "screen_preview": 24,
    "journal_single": 10,
    "journal_double": 18,
    "thesis_zh": 18,
}


@dataclass(frozen=True)
class FlowTheme:
    """Art-directed semantic treatment shared by every flow renderer."""

    name: str = "classic"
    flow: str = "#425466"
    data: str = "#3F8556"
    control: str = "#3973A8"
    failure: str = "#B54A42"
    feedback: str = "#6B5B95"
    label: str = "#425466"
    canvas: str = "#FFFFFF"
    ink: str = "#1F2933"
    muted: str = "#52606D"
    backplate: str = "#FFFFFF"
    lane_fill: str = "#F1F4F5"
    lane_stroke: str = "#A4B0B8"
    edge_width: float = 0.72
    node_stroke_width: float = 0.65
    roles: tuple[tuple[str, str, str], ...] = ()

    def colours(self, role: str) -> tuple[str, str]:
        for key, fill, stroke in self.roles:
            if key == role:
                return fill, stroke
        return ROLE_COLOURS.get(role, ROLE_COLOURS["core"])


def _theme_roles(mapping: dict[str, tuple[str, str]]) -> tuple[tuple[str, str, str], ...]:
    return tuple((role, fill, stroke) for role, (fill, stroke) in sorted(mapping.items()))


_CLASSIC_THEME = FlowTheme(roles=_theme_roles(ROLE_COLOURS))
_EDITORIAL_THEME = FlowTheme(
    name="editorial",
    flow="#53616B",
    data="#34755A",
    control="#2E668F",
    failure="#AE4D47",
    feedback="#705A92",
    label="#2D3941",
    canvas="#FCFCFA",
    ink="#1F2A33",
    muted="#64737E",
    backplate="#FCFCFA",
    lane_fill="#F1F4F5",
    lane_stroke="#A4B0B8",
    edge_width=0.72,
    node_stroke_width=0.68,
    roles=_theme_roles(
        {
            "external": ("#F4F6F7", "#687985"),
            "core": ("#E8F0F6", "#2E668F"),
            "data": ("#E8F2EC", "#34755A"),
            "model": ("#F1EAF3", "#815276"),
            "interface": ("#F8F0DE", "#96631D"),
            "risk": ("#F8E9E7", "#AE4D47"),
            "note": ("#F7F7F5", "#818C92"),
        }
    ),
)
_MONOCHROME_THEME = FlowTheme(
    name="monochrome",
    flow="#46515A",
    data="#46515A",
    control="#46515A",
    failure="#20272D",
    feedback="#69757D",
    label="#20272D",
    canvas="#FFFFFF",
    ink="#20272D",
    muted="#59656D",
    backplate="#FFFFFF",
    lane_fill="#F3F4F4",
    lane_stroke="#7C878D",
    edge_width=0.72,
    node_stroke_width=0.7,
    roles=_theme_roles(
        {
            "external": ("#FFFFFF", "#58656D"),
            "core": ("#E9ECEE", "#3E4A52"),
            "data": ("#F4F5F5", "#46515A"),
            "model": ("#E1E5E7", "#38454D"),
            "interface": ("#F7F7F5", "#526069"),
            "risk": ("#DDE1E3", "#20272D"),
            "note": ("#FAFAF8", "#727D83"),
        }
    ),
)

FLOW_THEMES: dict[str, FlowTheme] = {
    "classic": _CLASSIC_THEME,
    "editorial": _EDITORIAL_THEME,
    "nature": _EDITORIAL_THEME,
    "monochrome": _MONOCHROME_THEME,
}


FLOW_THEME = _EDITORIAL_THEME


def resolve_flow_theme(value: Any = None) -> FlowTheme:
    """Resolve ``diagram.style``/``diagram.theme`` to a registered theme."""

    requested = str(value or "editorial").strip().lower().replace(" ", "_")
    return FLOW_THEMES.get(requested, FLOW_THEMES["editorial"])


@dataclass
class DiagramNode:
    """A source-backed diagram node positioned in millimetres."""

    id: str
    label: str
    role: str
    shape: str
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    group: str = ""
    lane: str = ""
    rank: int | None = None
    order: int | None = None
    ports: tuple[str, ...] = ()
    min_width: float = 28.0
    min_height: float = 16.0
    emphasis: str = "normal"
    parent_id: str = ""
    stage: str = ""
    module: str = ""
    tensor_shape: str = ""
    repeat: int = 1
    view: str = "overview"
    title: str = ""


@dataclass
class DiagramEdge:
    """A directed relationship between two declared nodes."""

    source: str
    target: str
    label: str = ""
    dashed: bool = False
    relationship: str = "flow"
    id: str = ""
    kind: str = "success"
    source_port: str = ""
    target_port: str = ""
    priority: int = 0
    route: str = "auto"
    waypoints: tuple[Point, ...] = ()
    feedback: bool = False
    condition: str = ""
    route_points: tuple[Point, ...] = ()
    label_position: Point | None = None
    corridor: str = "rank-gap"
    channel_index: int = 0
    channel_count: int = 1


@dataclass
class DiagramGroup:
    """A quiet boundary behind related nodes."""

    id: str
    label: str
    role: str = "note"
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0


@dataclass
class DiagramModel:
    """Renderer-neutral publication layout."""

    figure_id: str
    kind: str
    page_name: str
    profile_name: str
    width_mm: float
    height_mm: float
    direction: str
    font_family: str
    cjk_required: bool
    cjk_font: str | None
    font_size_pt: float
    label_size_pt: float
    node_budget: int
    review_status: str
    topology: str = "dag"
    layout_engine: str = "builtin"
    style_name: str = "editorial"
    theme: FlowTheme = FLOW_THEME
    nodes: list[DiagramNode] = field(default_factory=list)
    edges: list[DiagramEdge] = field(default_factory=list)
    groups: list[DiagramGroup] = field(default_factory=list)
    lanes: list[Any] = field(default_factory=list)
    routes: list[Any] = field(default_factory=list)
    assets: list[dict[str, str]] = field(default_factory=list)
    issues: list[PublicationIssue] = field(default_factory=list)
    grid_mm: float = 5.0


def safe_stem(value: str) -> str:
    """Return a portable output-file stem without changing the figure identifier."""

    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value)).strip("._")
    return stem or "figure"


def _issue(severity: str, code: str, message: str, location: str = "") -> PublicationIssue:
    return PublicationIssue(severity, code, message, location)


def _as_records(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        if any(key in value for key in ("id", "label", "name", "source", "from")):
            return [value]
        records: list[dict[str, Any]] = []
        for key, item in value.items():
            if isinstance(item, dict):
                records.append({"id": key, **item})
        return records
    return []


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _float(value: Any, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _short_text(value: Any) -> str:
    return " ".join(str(value or "").replace("\r", "").split()).strip()


def _normalise(value: str) -> str:
    return re.sub(r"[\W_]+", "", value, flags=re.UNICODE).casefold()


def _text_width(value: str) -> int:
    return sum(2 if contains_cjk(char) else 1 for char in value)


def _wrap_text(value: str, max_width: int) -> list[str]:
    """Wrap CJK and Latin labels without truncating scientific terminology."""

    normalized = value.replace("\r", "").strip()
    if not normalized:
        return []
    lines: list[str] = []
    for paragraph in normalized.split("\n"):
        current = ""
        width = 0
        # Keep Latin scientific terms intact while allowing a CJK character
        # to occupy a double-width slot. A token longer than the line falls
        # back to character wrapping without breaking ordinary words.
        tokens = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]|[^\s\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+|\s+", paragraph)
        for token in tokens:
            token_width = sum(2 if contains_cjk(char) else 1 for char in token)
            if token.isspace():
                if current and width + len(token) <= max_width:
                    current += token
                    width += len(token)
                continue
            if current and width + token_width > max_width:
                lines.append(current.rstrip())
                current = ""
                width = 0
            if token_width <= max_width:
                current += token
                width += token_width
                continue
            for char in token:
                char_width = 2 if contains_cjk(char) else 1
                if current and width + char_width > max_width:
                    lines.append(current.rstrip())
                    current = ""
                    width = 0
                current += char
                width += char_width
        if current.strip():
            lines.append(current.rstrip())
    return lines or [normalized]


def _role(value: Any) -> str:
    requested = str(value or "core").strip().lower()
    return ROLE_ALIASES.get(requested, requested if requested in ROLE_COLOURS else "core")


def _shape(record: dict[str, Any], role: str) -> str:
    requested = str(record.get("shape") or record.get("type") or "").strip().lower()
    label = str(record.get("label") or record.get("name") or record.get("title") or "").strip().lower()
    if not requested and ("evidence boundary" in label or label.endswith(" boundary")):
        requested = "container"
    if requested in {"decision", "diamond"}:
        return "decision"
    if requested in {"data", "database", "storage", "cylinder"}:
        return "data"
    if requested in {"document", "file"}:
        return "document"
    if requested in {"note", "callout", "annotation"}:
        return "note"
    if requested in {"container", "boundary", "swimlane"}:
        return "container"
    if role == "data":
        return "data"
    if role == "risk":
        return "decision" if requested == "decision" else "note"
    return "process"


def _architecture_label(record: dict[str, Any], label: str) -> tuple[str, str, int]:
    """Compose concise editable module labels from architecture metadata."""

    tensor = _short_text(record.get("tensor_shape") or record.get("tensor") or record.get("shape_annotation"))
    try:
        repeat = max(1, int(record.get("repeat") or record.get("repeats") or record.get("depth") or 1))
    except (TypeError, ValueError):
        repeat = 1
    module = _short_text(record.get("module") or record.get("module_id") or record.get("operator"))
    if module and module.casefold() not in label.casefold():
        label = f"{label}\n{module}"
    if tensor and tensor.casefold() not in label.casefold():
        label = f"{label}\n{tensor}"
    if repeat > 1:
        label = f"{label}\n×{repeat}"
    return label, tensor, repeat


def _diagram_section(context: BuildContext) -> dict[str, Any]:
    section = _mapping(context.spec.get("diagram"))
    if section:
        return section
    # Keep the initial schema compact while tolerating explicit top-level
    # nodes/edges in hand-written specifications.
    return {
        key: context.spec[key]
        for key in ("nodes", "edges", "groups", "assets", "node_budget", "page_name", "layout")
        if key in context.spec
    }


def _layout_section(context: BuildContext, diagram: dict[str, Any]) -> dict[str, Any]:
    layout = dict(_mapping(context.spec.get("layout")))
    layout.update(_mapping(diagram.get("layout")))
    return layout


def _node_budget(context: BuildContext, diagram: dict[str, Any]) -> int:
    default = DEFAULT_NODE_BUDGET[context.profile]
    candidate = diagram.get("node_budget", context.spec.get("node_budget", default))
    try:
        return max(1, int(candidate))
    except (TypeError, ValueError):
        return default


def _resolve_font(nodes: Iterable[DiagramNode], edges: Iterable[DiagramEdge], profile_name: str) -> tuple[str, bool, str | None]:
    values = [node.label for node in nodes] + [edge.label for edge in edges]
    cjk = profile_name == "thesis_zh" or any(contains_cjk(value) for value in values)
    if not cjk:
        return "Arial, Helvetica, sans-serif", False, None
    installed = resolve_cjk_font()
    if installed:
        return f'"{installed}", Arial, sans-serif', True, installed
    return '"Noto Sans CJK SC", "Microsoft YaHei", Arial, sans-serif', True, None


def build_diagram_model(context: BuildContext) -> DiagramModel:
    """Validate a FigureSpec diagram section and produce shared route geometry."""

    profile = resolve_profile(context.profile)
    diagram = _diagram_section(context)
    layout = _layout_section(context, diagram)
    issues: list[PublicationIssue] = []
    raw_nodes = _as_records(diagram.get("nodes", []))
    raw_edges = _as_records(diagram.get("edges", []))
    if not raw_nodes:
        issues.append(_issue("P1", "DIAGRAM_NODES_MISSING", "Diagram requires at least one node.", "diagram.nodes"))

    direction = str(layout.get("direction") or "horizontal").strip().lower()
    if direction not in {"horizontal", "vertical"}:
        issues.append(_issue("P1", "DIAGRAM_DIRECTION_INVALID", "Layout direction must be horizontal or vertical.", "diagram.layout.direction"))
        direction = "horizontal"
    topology = str(layout.get("topology") or "dag").strip().lower()
    mode = str(layout.get("mode") or "auto").strip().lower()
    engine = str(layout.get("engine") or "auto").strip().lower()
    style_value = diagram.get("style") or diagram.get("theme") or layout.get("style") or layout.get("theme") or "editorial"
    if isinstance(style_value, dict):
        style_value = style_value.get("name") or style_value.get("theme") or style_value.get("id") or "editorial"
    theme = resolve_flow_theme(style_value)
    style_name = theme.name
    architecture_config = _mapping(diagram.get("architecture")) if str(context.figure.get("kind")) == "architecture" else {}
    if architecture_config:
        raw_nodes, architecture_metadata = normalize_architecture_records(raw_nodes, raw_edges, architecture_config)
    else:
        architecture_metadata = {}
    requested_height = _float(layout.get("height_mm"), 0.0)
    # Profiles retain a conservative default margin, while art-directed
    # specimens may request a measured inset when a dense topology must fit a
    # fixed journal box.  The inset is still bounded to keep arrowheads and
    # labels away from the page edge.
    # Keep a 5 mm structural grid usable inside narrow journal boxes. Seven
    # millimetres leaves a full grid cell plus arrowhead clearance while
    # avoiding the 185--190 mm overflow produced by a 10--12 mm inset.
    default_margin = 7.0
    if architecture_config:
        default_margin = 7.0
    margin = max(4.0, min(12.0, _float(layout.get("padding_mm"), default_margin)))
    architecture_defaults = architecture_layout_defaults(architecture_config, style_name=style_name)
    node_gap = max(6.0, _float(layout.get("node_gap_mm"), architecture_defaults["node_gap_mm"] if architecture_config else 10.0 if style_name == "editorial" else 8.0))
    rank_gap = max(6.0, _float(layout.get("rank_gap_mm"), architecture_defaults["rank_gap_mm"] if architecture_config else 10.0 if style_name == "editorial" else 8.0))
    lane_gap = max(6.0, _float(layout.get("lane_gap_mm"), 12.0 if style_name == "editorial" else 10.0))
    channel_gap = max(3.5, min(8.0, _float(layout.get("channel_gap_mm"), 6.0)))
    grid_mm = max(1.0, min(10.0, _float(layout.get("grid_mm"), 5.0)))

    nodes: list[DiagramNode] = []
    layout_nodes: list[LayoutNode] = []
    used_ids: set[str] = set()
    for index, record in enumerate(raw_nodes, start=1):
        requested_id = _short_text(record.get("id") or record.get("key") or f"node_{index}")
        node_id = safe_stem(requested_id)
        if not requested_id:
            issues.append(_issue("P1", "DIAGRAM_NODE_ID_MISSING", "Each node needs a stable id.", f"diagram.nodes[{index - 1}]"))
        if node_id in used_ids:
            issues.append(_issue("P1", "DIAGRAM_NODE_ID_DUPLICATE", f"Duplicate node id: {requested_id}.", f"diagram.nodes[{index - 1}]"))
            node_id = f"{node_id}_{index}"
        used_ids.add(node_id)
        label = _short_text(record.get("label") or record.get("name") or record.get("title"))
        if not label:
            label = node_id.replace("_", " ")
            issues.append(_issue("P1", "DIAGRAM_LABEL_MISSING", f"Node {requested_id} needs a short label.", f"diagram.nodes[{index - 1}]"))
        title = label
        role = _role(record.get("role") or record.get("type"))
        tensor_shape = ""
        repeat = 1
        module_name = ""
        if architecture_config:
            label, tensor_shape, repeat = _architecture_label(record, label)
            module_name = _short_text(record.get("module") or record.get("module_id") or record.get("operator"))
        shape = _shape(record, role)
        minimum = _mapping(record.get("min_size"))
        label_lines = [line.strip() for line in label.replace("\r", "").split("\n") if line.strip()] or [label]
        longest_line = max((_text_width(line) for line in label_lines), default=_text_width(label))
        longest_token = max((_text_width(token) for token in re.split(r"[\s/-]+", label) if token), default=longest_line)
        # A shape outline is not a usable text box. Reserve a real inner
        # clearance and extra width for the narrowed interior of a diamond.
        shape_padding = 7.0 if shape == "decision" else 5.5
        # Width follows the longest token so automatic diagrams remain within
        # the publication profile; explicit `min_size` is the escape hatch for
        # labels that need a wider single line. Multi-line labels are wrapped
        # by `_node_lines` before rendering.
        minimum_width = max(24.0 if architecture_config else 23.0, _float(minimum.get("width_mm", record.get("width_mm")), shape_padding + longest_token * max(profile.label_size * 0.18, 1.05)))
        if shape == "container" and "width_mm" not in minimum:
            minimum_width = max(minimum_width, min(profile.width_mm - 2 * margin, max(46.0, profile.width_mm * 0.52)))
        line_count = max(1, len(_wrap_text(label, max(12, int(minimum_width / 1.8)))))
        vertical_padding = 12.5 if shape == "document" else 11.0 if shape == "decision" else 10.0
        minimum_height = max(17.5 if shape == "document" else 16.5, _float(minimum.get("height_mm", record.get("height_mm")), vertical_padding + line_count * profile.label_size * 0.52))
        if architecture_config:
            # Architecture text uses the actual inner box, not the outline
            # width. Estimate title/detail lines separately so a long module
            # title wraps before touching the border and gains vertical room
            # without reducing the publication font size.
            capacity = max(8, int((minimum_width - 5.0) / max(profile.label_size * 0.19, 1.2)))
            def architecture_lines(value: str) -> list[str]:
                if not value:
                    return []
                if any(contains_cjk(char) for char in value):
                    return _wrap_text(value, capacity)
                return textwrap.wrap(value, width=capacity, break_long_words=False, break_on_hyphens=False) or []
            title_lines = architecture_lines(title)
            module_lines = architecture_lines(module_name)
            tensor_lines = architecture_lines(tensor_shape)
            title_height = len(title_lines) * profile.label_size * 0.3528 * 1.18
            detail_size = max(7.0, profile.label_size - 1.0)
            detail_count = len(module_lines) + len(tensor_lines) + (1 if repeat > 1 else 0)
            detail_height = detail_count * detail_size * 0.3528 * 1.18
            block_count = sum(bool(lines) for lines in (title_lines, module_lines, tensor_lines)) + (1 if repeat > 1 else 0)
            minimum_height = max(minimum_height, 7.0 + title_height + detail_height + max(0, block_count - 1) * 0.65)
        raw_lane = _short_text(record.get("lane") or record.get("group"))
        lane = safe_stem(raw_lane) if raw_lane else ""
        ports = tuple(str(port).strip().lower() for port in record.get("ports", []) if str(port).strip()) if isinstance(record.get("ports"), list) else ()
        rank = int(record["rank"]) if isinstance(record.get("rank"), int) else None
        order = int(record["order"]) if isinstance(record.get("order"), int) else None
        manual_position = Point(_float(record.get("x"), margin), _float(record.get("y"), margin)) if mode == "manual" else None
        node = DiagramNode(
            id=node_id,
            label=label,
            role=role,
            shape=shape,
            group=lane,
            lane=lane,
            rank=rank,
            order=order,
            ports=ports,
            min_width=minimum_width,
            min_height=minimum_height,
            emphasis=_short_text(record.get("emphasis") or "normal").lower(),
            parent_id=f"lane_{lane}" if topology == "swimlane" and lane else "1",
            stage=_short_text(record.get("stage") or record.get("stage_id")),
            module=module_name,
            tensor_shape=tensor_shape,
            repeat=repeat,
            view=_short_text(record.get("view") or "overview").lower(),
            title=title,
        )
        nodes.append(node)
        layout_nodes.append(
            LayoutNode(
                id=node.id,
                label=node.label,
                role=node.role,
                lane=node.lane,
                rank=node.rank,
                order=node.order,
                min_width=node.min_width,
                min_height=node.min_height,
                ports=node.ports,
                emphasis=node.emphasis,
                manual_position=manual_position,
                shape=node.shape,
            )
        )

    budget = _node_budget(context, diagram)
    if len(nodes) > budget:
        issues.append(_issue("P1", "DIAGRAM_NODE_BUDGET_EXCEEDED", f"Diagram has {len(nodes)}, exceeding its node budget of {budget}.", "diagram.nodes"))

    edges: list[DiagramEdge] = []
    layout_edges: list[LayoutEdge] = []
    node_ids = {node.id for node in nodes}
    for index, record in enumerate(raw_edges, start=1):
        source = safe_stem(_short_text(record.get("source") or record.get("from")))
        target = safe_stem(_short_text(record.get("target") or record.get("to")))
        location = f"diagram.edges[{index - 1}]"
        if source not in node_ids or target not in node_ids:
            issues.append(_issue("P1", "DIAGRAM_EDGE_ENDPOINT_INVALID", f"Edge {index} references an undeclared source or target.", location))
            continue
        if source == target:
            issues.append(_issue("P1", "DIAGRAM_SELF_EDGE", f"Edge {index} cannot connect a node to itself.", location))
            continue
        edge_id = safe_stem(_short_text(record.get("id") or f"edge_{index}"))
        kind = _short_text(record.get("kind") or "success").lower()
        route = _short_text(record.get("route") or "auto").lower()
        # Long-range residual/skip connections are kept off the primary
        # stage channels. This mirrors the visual convention used in mature
        # ML architecture figures: the main tensor path stays readable while
        # shortcut semantics are explicit through a dashed external route.
        feedback = bool(record.get("feedback")) or kind in {"feedback", "skip", "residual"} or route == "feedback"
        points: list[Point] = []
        for point in record.get("waypoints", []) if isinstance(record.get("waypoints"), list) else []:
            if isinstance(point, dict):
                points.append(Point(_float(point.get("x"), 0.0), _float(point.get("y"), 0.0)))
        edge = DiagramEdge(
            id=edge_id,
            source=source,
            target=target,
            label=_short_text(record.get("label") or record.get("relationship")),
            dashed=bool(record.get("dashed") or record.get("optional") or record.get("asynchronous")) or kind in {"optional", "failure", "feedback", "evidence", "annotation", "skip", "residual"},
            relationship=_short_text(record.get("relationship") or kind or "flow"),
            kind=kind,
            source_port=_short_text(record.get("source_port")).lower(),
            target_port=_short_text(record.get("target_port")).lower(),
            priority=int(record["priority"]) if isinstance(record.get("priority"), int) else 0,
            route=route,
            waypoints=tuple(points),
            feedback=feedback,
            condition=_short_text(record.get("condition")),
        )
        edges.append(edge)
        layout_edges.append(
            LayoutEdge(
                id=edge.id,
                source=edge.source,
                target=edge.target,
                label=edge.label,
                kind=edge.kind,
                source_port=edge.source_port,
                target_port=edge.target_port,
                priority=edge.priority,
                route=edge.route,
                waypoints=edge.waypoints,
                feedback=edge.feedback,
                condition=edge.condition,
                dashed=edge.dashed,
            )
        )
    if len(nodes) > 1 and not edges:
        issues.append(_issue("P1", "DIAGRAM_EDGES_MISSING", "A multi-node diagram requires declared relationships.", "diagram.edges"))
    if len(nodes) > 1:
        connected = {endpoint for edge in edges for endpoint in (edge.source, edge.target)}
        for node in nodes:
            if node.id not in connected:
                issues.append(_issue("P1", "DIAGRAM_ISOLATED_NODE", f"Node '{node.id}' is isolated from all declared relationships.", f"diagram.nodes.{node.id}"))

    # Architecture-specific semantic gates. They are intentionally kept in
    # the contract layer rather than in a renderer so Draw.io, SVG, and PNG
    # cannot silently disagree about what a model diagram means.
    if str(context.figure.get("kind")) == "architecture":
        architecture_mode = str(architecture_config.get("preset") or architecture_config.get("domain") or "system").strip().lower()
        arch_severity = "P1" if context.publication else "P2"
        if not architecture_config:
            issues.append(_issue(arch_severity, "ARCHITECTURE_CONTRACT_MISSING", "Architecture figures require diagram.architecture metadata; add stages/views and model semantics before publication.", "diagram.architecture"))
        stage_ids = [node.stage for node in nodes if node.stage]
        if architecture_mode in {"ml", "model", "neural", "deep_learning"}:
            distinct_stages = list(dict.fromkeys(stage_ids))
            if not 3 <= len(distinct_stages) <= 8:
                issues.append(_issue(arch_severity, "ARCHITECTURE_OVERVIEW_STAGE_COUNT", "ML architecture overviews should contain three to eight explicit major stages; move routine layers to a detail view.", "diagram.architecture.stages"))
            missing_stage = [node.id for node in nodes if not node.stage]
            if missing_stage:
                issues.append(_issue(arch_severity, "ARCHITECTURE_NODE_STAGE_MISSING", f"Every ML architecture node needs a stage/rank; missing: {', '.join(missing_stage)}.", "diagram.nodes"))
            for edge in edges:
                if edge.kind == "tensor":
                    source_node, target_node = next((n for n in nodes if n.id == edge.source), None), next((n for n in nodes if n.id == edge.target), None)
                    if source_node is None or target_node is None or not source_node.tensor_shape or not target_node.tensor_shape:
                        issues.append(_issue(arch_severity, "ARCHITECTURE_TENSOR_SHAPE_MISSING", f"Tensor edge {edge.id} requires source and target tensor_shape annotations.", f"diagram.edges.{edge.id}"))
                if edge.kind in {"skip", "residual"} and (not edge.dashed or not edge.feedback):
                    issues.append(_issue(arch_severity, "ARCHITECTURE_SHORTCUT_STYLE_INVALID", f"Shortcut edge {edge.id} must use a dashed external route.", f"diagram.edges.{edge.id}"))
                if edge.kind == "attention" and not any(token in edge.label.casefold() for token in ("q", "k", "v", "attention", "cross")):
                    issues.append(_issue(arch_severity, "ARCHITECTURE_ATTENTION_LABEL_MISSING", f"Attention edge {edge.id} needs an explicit direction or Q/K/V label.", f"diagram.edges.{edge.id}"))
            if not any(node.emphasis in {"primary", "hero", "focus"} for node in nodes):
                issues.append(_issue(arch_severity, "ARCHITECTURE_CONTRIBUTION_NOT_EMPHASIZED", "Mark the claimed contribution module with emphasis: primary.", "diagram.nodes"))
            views = architecture_config.get("views", [])
            if isinstance(views, list) and any(str(view).strip().lower() == "detail" for view in views) and not any(node.view == "detail" for node in nodes):
                issues.append(_issue(arch_severity, "ARCHITECTURE_DETAIL_VIEW_EMPTY", "A declared detail view requires at least one node with view: detail.", "diagram.architecture.views"))

    layout_result = layout_diagram(
        layout_nodes,
        layout_edges,
        LayoutOptions(
            topology=topology,
            direction=direction,
            mode=mode,
            engine=engine,
            padding=margin,
            rank_gap=rank_gap,
            node_gap=node_gap,
            lane_gap=lane_gap,
            channel_gap=channel_gap,
            page_width=profile.width_mm,
            page_height=requested_height or None,
            grid_mm=grid_mm,
        ),
    )
    for diagnostic in layout_result.diagnostics:
        issues.append(_issue(diagnostic.severity, diagnostic.code, diagnostic.message, diagnostic.location))
    # The publication page width is independent of the structural grid. A
    # quantized layout can be one grid cell wider than the nominal content
    # because its conservative padding was rounded upward (for example
    # 185 mm for a 183 mm double-column page). Prefer the profile width when
    # the actual node/route extents still fit; only expand the page when the
    # geometry genuinely cannot be centred without clipping.
    width_mm = profile.width_mm if layout_result.width <= profile.width_mm + max(grid_mm, 5.0) * 2 else layout_result.width
    extent_left = [box.x for box in layout_result.nodes]
    extent_right = [box.x + box.width for box in layout_result.nodes]
    extent_left.extend(point.x for route_geometry in layout_result.routes for point in route_geometry.points)
    extent_right.extend(point.x for route_geometry in layout_result.routes for point in route_geometry.points)
    # Lane rectangles are regenerated from node extents and may include a
    # rounded decorative right margin. Exclude that margin from the fit test;
    # the resolved lane pass below clips the frame to the publication page.
    content_left = min(extent_left, default=0.0)
    content_right = max(extent_right, default=layout_result.width)
    content_width = max(0.0, content_right - content_left)
    raw_offset = (width_mm - content_width) / 2.0 - content_left if content_width <= width_mm + 0.1 else 0.0
    # Keep centring deterministic while preserving the structural grid. The
    # remaining sub-grid imbalance is preferable to fractional node x/y.
    # Never trade the left inset for a perfectly symmetric page balance. A
    # negative snapped offset would place lane headers/arrowheads at x=0 and
    # makes the SVG text-clipping gate fail even when all nodes fit.
    x_offset = max(0.0, snap_geometry_value(raw_offset, grid_mm))
    # If centring on the profile page would place a route outside the canvas,
    # retain the expanded layout width and let the publication gate report a
    # real overflow instead of silently clipping geometry.
    shifted_left = content_left + x_offset
    shifted_right = content_right + x_offset
    if shifted_left < -0.1 or shifted_right > width_mm + 0.1:
        width_mm = layout_result.width
        x_offset = 0.0
    resolved_lanes = []
    for lane in layout_result.lanes:
        lane_x = lane.x + x_offset
        lane_width = lane.width
        if grid_mm > 0:
            available = max(grid_mm, width_mm - lane_x)
            # Keep lane frames on the same grid while preventing a rounded
            # 180 mm lane from extending past an 183 mm publication page.
            lane_width = min(lane_width, math.floor((available + 1e-9) / grid_mm) * grid_mm)
        else:
            lane_width = min(lane_width, max(0.0, width_mm - lane_x))
        resolved_lanes.append(replace(lane, x=lane_x, width=lane_width))
    resolved_routes = [
        replace(
            route_geometry,
            points=tuple(Point(point.x + x_offset, point.y) for point in route_geometry.points),
            label_anchor=(
                Point(route_geometry.label_anchor.x + x_offset, route_geometry.label_anchor.y)
                if route_geometry.label_anchor is not None
                else None
            ),
        )
        for route_geometry in layout_result.routes
    ]
    node_boxes = layout_result.node_map
    for node in nodes:
        box = node_boxes.get(node.id)
        if box is None:
            continue
        node.x, node.y, node.width, node.height = box.x + x_offset, box.y, box.width, box.height
        node.rank, node.order = box.rank, box.order
    resolved_route_map = {route_geometry.edge_id: route_geometry for route_geometry in resolved_routes}
    for edge in edges:
        route_geometry = resolved_route_map.get(edge.id)
        if route_geometry is None:
            continue
        edge.route_points = route_geometry.points
        edge.source_port = route_geometry.source_port
        edge.target_port = route_geometry.target_port
        edge.label_position = route_geometry.label_anchor
        edge.corridor = route_geometry.corridor
        edge.channel_index = route_geometry.channel_index
        edge.channel_count = route_geometry.channel_count

    height_mm = layout_result.height
    if width_mm > profile.width_mm + 0.1:
        issues.append(_issue("P1", "DIAGRAM_WIDTH_OVERFLOW", "Topology layout exceeds the selected profile width; simplify or split the diagram.", "diagram.layout"))
    if height_mm > MAX_HEIGHT_MM:
        issues.append(_issue("P1", "DIAGRAM_HEIGHT_OVERFLOW", f"Topology layout height {height_mm:.1f} mm exceeds the {MAX_HEIGHT_MM:.0f} mm maximum.", "diagram.layout.height_mm"))

    group_records = _as_records(diagram.get("groups", []))
    group_labels = {safe_stem(_short_text(record.get("id") or record.get("key"))): _short_text(record.get("label") or record.get("name")) for record in group_records}
    group_roles = {safe_stem(_short_text(record.get("id") or record.get("key"))): _role(record.get("role")) for record in group_records}
    groups: list[DiagramGroup] = []
    if topology == "swimlane":
        for lane in resolved_lanes:
            groups.append(DiagramGroup(lane.id, group_labels.get(lane.id) or lane.label, group_roles.get(lane.id, "core"), lane.x, lane.y, lane.width, lane.height))
    else:
        for group_id in sorted({node.group for node in nodes if node.group}):
            members = [node for node in nodes if node.group == group_id]
            if not members:
                continue
            pad_x, pad_y, header = 3.5, 1.5, 3.0
            min_x = max(1.5, min(node.x for node in members) - pad_x)
            min_y = max(1.5, min(node.y for node in members) - pad_y - header)
            max_x = min(width_mm - 1.5, max(node.x + node.width for node in members) + pad_x)
            max_y = min(height_mm - 1.5, max(node.y + node.height for node in members) + pad_y)
            groups.append(DiagramGroup(group_id, group_labels.get(group_id) or group_id.replace("_", " "), group_roles.get(group_id, "note"), snap_geometry_value(min_x, grid_mm), snap_geometry_value(min_y, grid_mm), snap_geometry_value(max_x - min_x, grid_mm), snap_geometry_value(max_y - min_y, grid_mm)))

    normalized_caption = _normalise(str(context.figure.get("caption", "")))
    for node in nodes:
        if _text_width(node.label) > 72:
            issues.append(_issue("P1", "DIAGRAM_LABEL_TOO_LONG", f"Node '{node.id}' has a long explanatory label; move detail to the caption or legend.", f"diagram.nodes.{node.id}"))
        if len(normalized_caption) > 20 and normalized_caption in _normalise(node.label):
            issues.append(_issue("P1", "DIAGRAM_CAPTION_ON_CANVAS", "A figure caption must stay outside the canvas.", f"diagram.nodes.{node.id}"))
        if re.match(r"^(?:figure|fig\\.?|图)\s*\d", node.label, flags=re.IGNORECASE):
            issues.append(_issue("P1", "DIAGRAM_TITLE_ON_CANVAS", "Figure titles and numbers must stay outside the canvas.", f"diagram.nodes.{node.id}"))
    for edge in edges:
        if _text_width(edge.label) > 52:
            issues.append(_issue("P1", "DIAGRAM_EDGE_LABEL_TOO_LONG", "Edge labels must be concise relationship labels.", f"diagram.edges.{edge.source}->{edge.target}"))

    font_family, cjk_required, cjk_font = _resolve_font(nodes, edges, context.profile)
    if cjk_required and not cjk_font:
        issues.append(_issue("P1" if context.publication else "P2", "CJK_FONT_UNAVAILABLE", "No installed CJK font was found for diagram labels.", "diagram.nodes"))
    review = _mapping(context.spec.get("visual_review"))
    raw_assets = _as_records(diagram.get("assets", []))
    assets = [{"id": _short_text(asset.get("id") or f"asset_{index}"), "source": _short_text(asset.get("source") or asset.get("path") or "user-provided"), "license": _short_text(asset.get("license") or "not-applicable"), "purpose": _short_text(asset.get("purpose") or "diagram element")} for index, asset in enumerate(raw_assets, start=1)]
    model = DiagramModel(
        figure_id=str(context.figure["id"]), kind=str(context.figure["kind"]), page_name=_short_text(diagram.get("page_name") or context.figure["id"].replace("_", " ")),
        profile_name=context.profile, width_mm=width_mm, height_mm=height_mm, direction=direction,
        font_family=font_family, cjk_required=cjk_required, cjk_font=cjk_font,
        font_size_pt=profile.font_size, label_size_pt=profile.label_size, node_budget=budget,
        review_status=str(review.get("status") or "pending").strip().lower(), topology=topology,
        style_name=style_name, theme=theme,
        layout_engine=layout_result.engine, nodes=nodes, edges=edges, groups=groups,
        lanes=resolved_lanes, routes=resolved_routes, assets=assets, issues=issues, grid_mm=grid_mm,
    )
    _resolve_edge_label_positions(model)
    return model


def colours_for(role: str, theme: FlowTheme | None = None) -> tuple[str, str]:
    """Return role colours from the active theme (legacy one-arg API kept)."""

    return (theme or FLOW_THEME).colours(role)


def _node_visual(node: DiagramNode, theme: FlowTheme | None = None) -> tuple[str, str, str, float]:
    """Return fill, stroke, text colour and line width for a semantic node.

    ``emphasis`` is deliberately a small vocabulary.  It gives art-directed
    examples a clear visual hierarchy without making the FigureSpec depend on
    backend-specific style strings.
    """

    active_theme = theme or FLOW_THEME
    fill, stroke = colours_for(node.role, active_theme)
    emphasis = str(node.emphasis or "normal").strip().lower()
    if emphasis in {"primary", "hero", "focus"}:
        return stroke, stroke, "#FFFFFF", max(0.8, active_theme.node_stroke_width + 0.15)
    if emphasis in {"terminal", "output", "input"}:
        return active_theme.canvas, stroke, active_theme.ink, max(0.8, active_theme.node_stroke_width + 0.05)
    return fill, stroke, active_theme.ink, active_theme.node_stroke_width


def _connection_points(source: DiagramNode, target: DiagramNode) -> tuple[tuple[float, float], tuple[float, float]]:
    source_center = (source.x + source.width / 2, source.y + source.height / 2)
    target_center = (target.x + target.width / 2, target.y + target.height / 2)
    dx = target_center[0] - source_center[0]
    dy = target_center[1] - source_center[1]
    if abs(dx) >= abs(dy):
        return (
            (source.x + source.width if dx >= 0 else source.x, source_center[1]),
            (target.x if dx >= 0 else target.x + target.width, target_center[1]),
        )
    return (
        (source_center[0], source.y + source.height if dy >= 0 else source.y),
        (target_center[0], target.y if dy >= 0 else target.y + target.height),
    )


def _edge_points(edge: DiagramEdge, nodes: dict[str, DiagramNode]) -> tuple[Point, ...]:
    """Return frozen route geometry, retaining a defensive legacy fallback."""

    if len(edge.route_points) >= 2:
        return edge.route_points
    source = nodes[edge.source]
    target = nodes[edge.target]
    start, end = _connection_points(source, target)
    return (Point(*start), Point(*end))


def _edge_label_anchor(edge: DiagramEdge, points: tuple[Point, ...]) -> Point:
    if edge.label_position is not None:
        return edge.label_position
    longest = max(zip(points, points[1:]), key=lambda segment: abs(segment[1].x - segment[0].x) + abs(segment[1].y - segment[0].y))
    return Point((longest[0].x + longest[1].x) / 2, (longest[0].y + longest[1].y) / 2 - 1.8)


def _label_box(anchor: Point, label: str, font_size_pt: float) -> tuple[float, float, float, float]:
    lines = _wrap_text(label, 28)
    width = max((_text_width(line) for line in lines), default=1) * max(font_size_pt * 0.3528 * 0.48, 0.65) + 1.8
    height = max(1, len(lines)) * font_size_pt * 0.3528 * 1.22 + 1.8
    return (anchor.x - width / 2, anchor.y - height / 2, anchor.x + width / 2, anchor.y + height / 2)


def _boxes_overlap(first: tuple[float, float, float, float], second: tuple[float, float, float, float], clearance: float = 0.15) -> bool:
    return first[0] < second[2] - clearance and first[2] > second[0] + clearance and first[1] < second[3] - clearance and first[3] > second[1] + clearance


def _route_intersects_box(points: tuple[Point, ...], box: tuple[float, float, float, float]) -> bool:
    for first, second in zip(points, points[1:]):
        left, right = sorted((first.x, second.x))
        top, bottom = sorted((first.y, second.y))
        if right < box[0] or left > box[2] or bottom < box[1] or top > box[3]:
            continue
        if abs(first.x - second.x) < 0.01:
            if box[0] <= first.x <= box[2] and bottom >= box[1] and top <= box[3]:
                return True
        elif abs(first.y - second.y) < 0.01:
            if box[1] <= first.y <= box[3] and right >= box[0] and left <= box[2]:
                return True
    return False


def _resolve_edge_label_positions(model: DiagramModel) -> None:
    """Place relationship labels in free route-adjacent space."""

    occupied: list[tuple[float, float, float, float]] = []
    node_boxes = [(node.id, (node.x, node.y, node.x + node.width, node.y + node.height)) for node in model.nodes]
    for edge in model.edges:
        if not edge.label or len(edge.route_points) < 2:
            continue
        font_size = max(7.0, model.label_size_pt - 0.5)
        segments = sorted(
            zip(edge.route_points, edge.route_points[1:]),
            key=lambda segment: (
                abs(segment[1].x - segment[0].x) >= abs(segment[1].y - segment[0].y)
                if model.direction == "horizontal"
                else abs(segment[1].y - segment[0].y) > abs(segment[1].x - segment[0].x),
                abs(segment[1].x - segment[0].x) + abs(segment[1].y - segment[0].y),
            ),
            reverse=True,
        )
        candidates: list[Point] = []
        for first, second in segments:
            midpoint = Point((first.x + second.x) / 2, (first.y + second.y) / 2)
            horizontal = abs(second.x - first.x) >= abs(second.y - first.y)
            for distance in (4.5, 7.0, 10.0, 13.0, 16.0, 21.0):
                if horizontal:
                    candidates.extend((Point(midpoint.x, midpoint.y - distance), Point(midpoint.x, midpoint.y + distance)))
                else:
                    candidates.extend((Point(midpoint.x - distance, midpoint.y), Point(midpoint.x + distance, midpoint.y)))
            # Dense hubs can leave both normal sides occupied by another
            # route or label. Tangentially shifted candidates provide a
            # deterministic escape pocket without changing route geometry.
            for distance in (6.0, 12.0, 18.0):
                for dx in (-distance, distance):
                    for dy in (-distance, distance):
                        candidates.append(Point(midpoint.x + dx, midpoint.y + dy))
        candidates.append(_edge_label_anchor(edge, edge.route_points))
        chosen: Point | None = None
        for candidate in candidates:
            box = _label_box(candidate, edge.label, font_size)
            if box[0] < 0.5 or box[1] < 0.5 or box[2] > model.width_mm - 0.5 or box[3] > model.height_mm - 0.5:
                continue
            if any(_boxes_overlap(box, node_box, -1.8) for _, node_box in node_boxes):
                continue
            if any(_boxes_overlap(box, previous, -0.8) for previous in occupied):
                continue
            route_clearance_box = (box[0] - 1.0, box[1] - 1.0, box[2] + 1.0, box[3] + 1.0)
            if any(other is not edge and _route_intersects_box(other.route_points, route_clearance_box) for other in model.edges):
                continue
            chosen = candidate
            occupied.append(box)
            break
        if chosen is None:
            chosen = _edge_label_anchor(edge, edge.route_points)
            occupied.append(_label_box(chosen, edge.label, font_size))
        edge.label_position = chosen


def _edge_colour(edge: DiagramEdge, theme: FlowTheme | None = None) -> str:
    active_theme = theme or FLOW_THEME
    return {
        "data": active_theme.data,
        "control": active_theme.control,
        "failure": active_theme.failure,
        "feedback": active_theme.feedback,
        "evidence": active_theme.feedback,
        "annotation": active_theme.feedback,
        "skip": active_theme.feedback,
        "residual": active_theme.feedback,
        "attention": active_theme.control,
        "tensor": active_theme.data,
    }.get(edge.kind, active_theme.flow)


def _node_lines(node: DiagramNode, font_size_pt: float) -> list[str]:
    character_capacity = max(12, int(node.width / max(font_size_pt * 0.19, 1.2)))
    if any(contains_cjk(char) for char in node.label):
        return _wrap_text(node.label, character_capacity)
    lines: list[str] = []
    for paragraph in node.label.replace("\r", "").split("\n"):
        lines.extend(textwrap.wrap(paragraph, width=character_capacity, break_long_words=False, break_on_hyphens=False) or [""])
    return lines


def _architecture_text_blocks(node: DiagramNode, font_size_pt: float) -> list[tuple[list[str], float, str]]:
    """Return title/detail blocks for a publication model node."""

    capacity = max(8, int((node.width - 5.0) / max(font_size_pt * 0.19, 1.2)))
    wrap = lambda value: _wrap_text(value, capacity) if any(contains_cjk(char) for char in value) else (textwrap.wrap(value, width=capacity, break_long_words=False, break_on_hyphens=False) or [])
    title = wrap(node.title or node.label.split("\n", 1)[0])
    detail_size = max(7.0, font_size_pt - 1.0)
    blocks: list[tuple[list[str], float, str]] = [(title, font_size_pt, "600")]
    if node.module:
        blocks.append((wrap(node.module), detail_size, "400"))
    if node.tensor_shape:
        blocks.append((wrap(node.tensor_shape), detail_size, "400"))
    if node.repeat > 1:
        blocks.append(([f"×{node.repeat}"], detail_size, "600"))
    return [(lines, size, weight) for lines, size, weight in blocks if lines]


def _append_architecture_text(parent: ET.Element, node: DiagramNode, model: DiagramModel, fill: str) -> None:
    blocks = _architecture_text_blocks(node, model.label_size_pt)
    heights = [len(lines) * size * 0.3528 * 1.18 for lines, size, _ in blocks]
    gap = 0.65
    total = sum(heights) + gap * max(0, len(blocks) - 1)
    cursor = node.y + node.height / 2 - total / 2
    for (lines, size, weight), height in zip(blocks, heights):
        center = cursor + height / 2
        _append_text(parent, lines, node.x + node.width / 2, center, model.font_family, size, weight=weight, fill=fill, node_id=node.id)
        cursor += height + gap


def _append_text(
    parent: ET.Element,
    lines: list[str],
    x: float,
    y: float,
    font_family: str,
    font_size_pt: float,
    *,
    weight: str = "400",
    anchor: str = "middle",
    fill: str = "#1F2933",
    node_id: str = "",
) -> None:
    if not lines:
        return
    # Keep the physical left edge explicit.  The package QA intentionally
    # uses a conservative left-anchored text-box estimate, so representing a
    # centred label as a left-anchored text element avoids false clipping while
    # preserving the same visual centre.
    font_mm = font_size_pt * 0.3528
    estimated_width = max(
        sum(font_mm * (0.95 if contains_cjk(char) else 0.54) for char in line) if line else 0.0
        for line in lines
    )
    element_x = x
    element_anchor = anchor
    if anchor == "middle":
        element_x = x - estimated_width / 2
        element_anchor = "start"
    elif anchor == "end":
        element_x = x - estimated_width
        element_anchor = "start"
    text = ET.SubElement(
        parent,
        "text",
        {
            "x": f"{element_x:.3f}",
            "y": f"{y:.3f}",
            "font-family": font_family,
            # The SVG viewBox is expressed in millimetres.  A unitless SVG
            # font-size therefore keeps QA geometry and final physical text
            # size in the same coordinate system (1 pt = 0.3528 mm).
            "font-size": f"{font_size_pt * 0.3528:.3f}",
            "font-weight": weight,
            "fill": fill,
            "text-anchor": element_anchor,
            "dominant-baseline": "middle",
        },
    )
    if node_id:
        text.set("data-node-label-for", node_id)
    line_height = font_size_pt * 0.3528 * 1.22
    start = y - ((len(lines) - 1) * line_height) / 2
    for index, line in enumerate(lines):
        tspan = ET.SubElement(text, "tspan", {"x": f"{element_x:.3f}", "y": f"{start + index * line_height:.3f}"})
        runs = svg_runs(line)
        if len(runs) == 1 and runs[0].script == "normal":
            tspan.text = line
            continue
        for run in runs:
            if run.script == "normal":
                # Keep adjacent normal runs as text nodes; ElementTree only
                # exposes one text slot, so append subsequent text to the
                # previous child tail when needed.
                if len(tspan) == 0 and tspan.text is None:
                    tspan.text = run.text
                elif len(tspan):
                    tspan[-1].tail = (tspan[-1].tail or "") + run.text
                else:
                    tspan.text = (tspan.text or "") + run.text
                continue
            child = ET.SubElement(
                tspan,
                "tspan",
                {
                    "baseline-shift": "sub" if run.script == "sub" else "super",
                    "font-size": "70%",
                },
            )
            child.text = run.text


def _append_text_backplate(
    parent: ET.Element,
    lines: list[str],
    x: float,
    y: float,
    font_size_pt: float,
    *,
    pad_mm: float = 0.9,
    backplate: str = "#FFFFFF",
) -> None:
    """Place a quiet white plate behind a relationship label."""

    if not lines:
        return
    max_width = max(_text_width(line) for line in lines) * max(font_size_pt * 0.3528 * 0.48, 0.65)
    line_height = font_size_pt * 0.3528 * 1.22
    height = len(lines) * line_height + pad_mm * 2
    ET.SubElement(
        parent,
        "rect",
        {
            "x": f"{x - max_width / 2 - pad_mm:.3f}",
            "y": f"{y - height / 2:.3f}",
            "width": f"{max_width + 2 * pad_mm:.3f}",
            "height": f"{height:.3f}",
            "rx": "0.7",
            "fill": backplate,
            "fill-opacity": "0.96",
            "stroke": "none",
        },
    )


def _svg_node(parent: ET.Element, node: DiagramNode, model: DiagramModel) -> None:
    fill, stroke, text_colour, line_width = _node_visual(node, model.theme)
    attrs = {"fill": fill, "stroke": stroke, "stroke-width": f"{line_width:.2f}", "data-node-id": node.id, "data-role": node.role, "data-node-shape": node.shape, "data-emphasis": node.emphasis}
    if node.rank is not None:
        attrs["data-node-rank"] = str(node.rank)
    if node.order is not None:
        attrs["data-node-order"] = str(node.order)
    if node.lane:
        attrs["data-lane"] = node.lane
    if node.ports:
        attrs["data-ports"] = ",".join(node.ports)
    if node.shape == "decision":
        points = [
            (node.x + node.width / 2, node.y),
            (node.x + node.width, node.y + node.height / 2),
            (node.x + node.width / 2, node.y + node.height),
            (node.x, node.y + node.height / 2),
        ]
        ET.SubElement(parent, "polygon", {**attrs, "points": " ".join(f"{x:.3f},{y:.3f}" for x, y in points)})
    elif node.shape == "document":
        x, y, w, h = node.x, node.y, node.width, node.height
        path = f"M {x:.3f} {y:.3f} H {x + w:.3f} V {y + h - 2:.3f} Q {x + w * .75:.3f} {y + h + 1:.3f} {x + w * .5:.3f} {y + h - .3:.3f} Q {x + w * .25:.3f} {y + h - 1.5:.3f} {x:.3f} {y + h:.3f} Z"
        ET.SubElement(parent, "path", {**attrs, "d": path})
    elif node.shape == "data":
        ET.SubElement(parent, "rect", {**attrs, "x": f"{node.x:.3f}", "y": f"{node.y:.3f}", "width": f"{node.width:.3f}", "height": f"{node.height:.3f}", "rx": "2.1", "ry": "2.1"})
        ET.SubElement(parent, "path", {"d": f"M {node.x:.3f} {node.y + 3:.3f} C {node.x + node.width * .25:.3f} {node.y + 5:.2f}, {node.x + node.width * .75:.3f} {node.y + 5:.2f}, {node.x + node.width:.3f} {node.y + 3:.3f}", "fill": "none", "stroke": stroke, "stroke-width": "0.45"})
    elif node.shape == "container":
        ET.SubElement(parent, "rect", {**attrs, "x": f"{node.x:.3f}", "y": f"{node.y:.3f}", "width": f"{node.width:.3f}", "height": f"{node.height:.3f}", "rx": "1.2", "ry": "1.2", "stroke-dasharray": "2.2 1.6", "fill-opacity": "0.42"})
    else:
        ET.SubElement(parent, "rect", {**attrs, "x": f"{node.x:.3f}", "y": f"{node.y:.3f}", "width": f"{node.width:.3f}", "height": f"{node.height:.3f}", "rx": "1.9" if node.shape != "note" else "0.8", "ry": "1.9" if node.shape != "note" else "0.8"})
    # The document outline curves into its lower box, so lift its text centre
    # slightly rather than allowing the baseline to crowd the curve.
    text_y = node.y + node.height / 2 - (0.8 if node.shape == "document" else 0.0)
    if model.kind == "architecture" and (node.module or node.tensor_shape or node.repeat > 1):
        _append_architecture_text(parent, node, model, text_colour)
    else:
        _append_text(parent, _node_lines(node, model.label_size_pt), node.x + node.width / 2, text_y, model.font_family, model.label_size_pt, weight="600" if node.emphasis in {"primary", "hero", "focus"} else "500", fill=text_colour, node_id=node.id)


def write_svg(model: DiagramModel, path: Path) -> None:
    """Write an editable-text SVG at its final physical dimensions."""

    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.Element(
        "{http://www.w3.org/2000/svg}svg",
        {
            "width": f"{model.width_mm:.2f}mm",
            "height": f"{model.height_mm:.2f}mm",
            "viewBox": f"0 0 {model.width_mm:.3f} {model.height_mm:.3f}",
            "role": "img",
            "aria-labelledby": "diagram-title diagram-description",
            "data-topology": model.topology,
            "data-direction": model.direction,
            "data-grid-mm": f"{model.grid_mm:g}",
        },
    )
    title = ET.SubElement(root, "title", {"id": "diagram-title"})
    title.text = model.figure_id
    description = ET.SubElement(root, "desc", {"id": "diagram-description"})
    description.text = f"Editable {model.kind} diagram with {len(model.nodes)} nodes and {len(model.edges)} directed relationships."
    defs = ET.SubElement(root, "defs")
    marker = ET.SubElement(defs, "marker", {"id": "arrowhead", "viewBox": "0 0 10 10", "refX": "8.4", "refY": "5", "markerWidth": "3", "markerHeight": "3", "orient": "auto-start-reverse"})
    ET.SubElement(marker, "path", {"d": "M 0 0 L 10 5 L 0 10 z", "fill": model.theme.flow})
    ET.SubElement(root, "rect", {"x": "0", "y": "0", "width": f"{model.width_mm:.3f}", "height": f"{model.height_mm:.3f}", "fill": model.theme.canvas})

    boundaries = ET.SubElement(root, "g", {"id": "boundaries"})
    for group in model.groups:
        fill, stroke = colours_for(group.role, model.theme)
        is_lane = model.topology == "swimlane"
        if is_lane and model.style_name == "editorial":
            fill, stroke = model.theme.lane_fill, model.theme.lane_stroke
        boundary_attrs = {"x": f"{group.x:.3f}", "y": f"{group.y:.3f}", "width": f"{group.width:.3f}", "height": f"{group.height:.3f}", "rx": "1.6" if is_lane else "2.4", "ry": "1.6" if is_lane else "2.4", "fill": fill, "fill-opacity": "0.52" if is_lane and model.style_name == "editorial" else "0.25" if model.style_name == "editorial" else "0.36", "stroke": stroke, "stroke-width": "0.42", "data-group-id": group.id}
        if not is_lane:
            boundary_attrs["stroke-dasharray"] = "1.4 1.4"
        ET.SubElement(boundaries, "rect", boundary_attrs)
        group_font_size = max(7.0, model.label_size_pt - 0.5)
        group_label_y = group.y + (max(2.8, group_font_size * 0.4) if is_lane else 3.0)
        _append_text_backplate(boundaries, [group.label], group.x + 2.3 + _text_width(group.label) * 0.5, group_label_y, group_font_size, pad_mm=0.45, backplate=model.theme.backplate)
        _append_text(boundaries, [group.label], group.x + 2.3, group_label_y, model.font_family, group_font_size, anchor="start", weight="600", fill=model.theme.muted)

    edges_layer = ET.SubElement(root, "g", {"id": "relationships", "fill": "none"})
    node_index = {node.id: node for node in model.nodes}
    for index, edge in enumerate(model.edges, start=1):
        points = _edge_points(edge, node_index)
        path_commands = [f"M {points[0].x:.3f} {points[0].y:.3f}"]
        path_commands.extend(f"L {point.x:.3f} {point.y:.3f}" for point in points[1:])
        edge_attrs = {"d": " ".join(path_commands), "stroke": _edge_colour(edge, model.theme), "stroke-width": f"{model.theme.edge_width:.2f}", "stroke-linecap": "round", "stroke-linejoin": "round", "marker-end": "url(#arrowhead)", "data-edge-id": edge.id or str(index), "data-edge-source": edge.source, "data-edge-target": edge.target, "data-edge-kind": edge.kind, "data-corridor": edge.corridor, "data-source-port": edge.source_port, "data-target-port": edge.target_port, "data-feedback": "1" if edge.feedback else "0"}
        if edge.dashed:
            edge_attrs["stroke-dasharray"] = "2.0 1.6"
        ET.SubElement(edges_layer, "path", edge_attrs)
        if edge.label:
            label = _edge_label_anchor(edge, points)
            edge_lines = _wrap_text(edge.label, 28)
            edge_font_size = max(7.0, model.label_size_pt - 0.5)
            label_group = ET.SubElement(edges_layer, "g", {"data-edge-label": edge.id or str(index)})
            _append_text_backplate(label_group, edge_lines, label.x, label.y, edge_font_size, backplate=model.theme.backplate)
            _append_text(label_group, edge_lines, label.x, label.y, model.font_family, edge_font_size, fill=model.theme.label)

    nodes_layer = ET.SubElement(root, "g", {"id": "nodes"})
    for node in model.nodes:
        _svg_node(nodes_layer, node, model)

    path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _mpl_patch(ax: Any, node: DiagramNode, theme: FlowTheme | None = None) -> Any:
    from matplotlib import patches

    fill, stroke, _, line_width = _node_visual(node, theme)
    kwargs = {"facecolor": fill, "edgecolor": stroke, "linewidth": line_width, "zorder": 3}
    if node.shape == "container":
        kwargs["linestyle"] = (0, (2.2, 1.6))
        kwargs["alpha"] = 0.65
    if node.shape == "decision":
        return patches.Polygon(
            [(node.x + node.width / 2, node.y), (node.x + node.width, node.y + node.height / 2), (node.x + node.width / 2, node.y + node.height), (node.x, node.y + node.height / 2)],
            closed=True,
            **kwargs,
        )
    if node.shape == "document":
        return patches.FancyBboxPatch((node.x, node.y), node.width, node.height, boxstyle="round,pad=0,rounding_size=1.1", **kwargs)
    return patches.FancyBboxPatch((node.x, node.y), node.width, node.height, boxstyle="round,pad=0,rounding_size=1.5" if node.shape != "note" else "round,pad=0,rounding_size=0.5", **kwargs)


def render_matplotlib_exports(model: DiagramModel, export_dir: Path, *, publication: bool) -> tuple[list[Path], list[PublicationIssue]]:
    """Render deterministic PDF/PNG review exports when Matplotlib is available."""

    try:
        import matplotlib

        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
        from matplotlib.patches import FancyArrowPatch, Rectangle
    except ImportError:
        severity = "P1" if publication else "P2"
        return [], [_issue(severity, "DIAGRAM_RENDERER_UNAVAILABLE", "Matplotlib is required for PDF/PNG diagram exports; the editable source was still written.", "exports")]

    stem = safe_stem(model.figure_id)
    pdf_path = export_dir / f"{stem}.pdf"
    png_path = export_dir / f"{stem}.png"
    preview_path = export_dir / f"{stem}-preview.png"
    try:
        fig = plt.figure(figsize=(mm_to_inches(model.width_mm), mm_to_inches(model.height_mm)), facecolor=model.theme.canvas)
        ax = fig.add_axes((0, 0, 1, 1))
        # Matplotlib expects one family name rather than an SVG/CSS fallback
        # list.  DejaVu Sans is bundled with Matplotlib and keeps PDF font
        # evidence deterministic when no CJK labels are present.
        render_font = model.cjk_font or "DejaVu Sans"
        ax.set_xlim(0, model.width_mm)
        ax.set_ylim(model.height_mm, 0)
        ax.set_axis_off()
        for group in model.groups:
            fill, stroke = colours_for(group.role, model.theme)
            ax.add_patch(Rectangle((group.x, group.y), group.width, group.height, facecolor=fill, edgecolor=stroke, alpha=0.25 if model.style_name == "editorial" else 0.30, linewidth=0.55, linestyle=(0, (2, 2)), zorder=0))
            group_label_y = group.y + (max(2.8, (model.label_size_pt - 0.5) * 0.4) if model.topology == "swimlane" else 3.0)
            ax.text(group.x + 2.3, group_label_y, group.label, ha="left", va="center", fontsize=max(7.0, model.label_size_pt - 0.5), fontfamily=render_font, fontweight="semibold", color=model.theme.muted, bbox={"facecolor": model.theme.backplate, "edgecolor": "none", "pad": 0.5}, zorder=1)
        node_index = {node.id: node for node in model.nodes}
        for edge in model.edges:
            points = _edge_points(edge, node_index)
            colour = _edge_colour(edge, model.theme)
            for start, end in zip(points, points[1:]):
                ax.plot((start.x, end.x), (start.y, end.y), linewidth=0.75, color=colour, linestyle=(0, (3, 2)) if edge.dashed else "solid", solid_capstyle="round", zorder=2)
            start, end = points[-2], points[-1]
            ax.add_patch(FancyArrowPatch((start.x, start.y), (end.x, end.y), arrowstyle="-|>", mutation_scale=9, linewidth=0.75, color=colour, linestyle=(0, (3, 2)) if edge.dashed else "solid", shrinkA=0, shrinkB=0, zorder=2))
            if edge.label:
                label = _edge_label_anchor(edge, points)
                ax.text(label.x, label.y, edge.label, ha="center", va="center", fontsize=max(7.0, model.label_size_pt - 0.5), fontfamily=render_font, color=model.theme.label, bbox={"facecolor": model.theme.backplate, "edgecolor": "none", "pad": 0.4}, zorder=4)
        for node in model.nodes:
            ax.add_patch(_mpl_patch(ax, node, model.theme))
            _, _, text_colour, _ = _node_visual(node, model.theme)
            if model.kind == "architecture" and (node.module or node.tensor_shape or node.repeat > 1):
                blocks = _architecture_text_blocks(node, model.label_size_pt)
                heights = [len(lines) * size * 0.3528 * 1.18 for lines, size, _ in blocks]
                total = sum(heights) + 0.65 * max(0, len(blocks) - 1)
                cursor = node.y + node.height / 2 - total / 2
                for (lines, size, weight), height in zip(blocks, heights):
                    ax.text(node.x + node.width / 2, cursor + height / 2, "\n".join(lines), ha="center", va="center", fontsize=size, fontfamily=render_font, fontweight="semibold" if weight == "600" else "normal", color=text_colour, zorder=4, linespacing=1.12)
                    cursor += height + 0.65
            else:
                ax.text(node.x + node.width / 2, node.y + node.height / 2, "\n".join(_node_lines(node, model.label_size_pt)), ha="center", va="center", fontsize=model.label_size_pt, fontfamily=render_font, fontweight="semibold" if node.emphasis in {"primary", "hero", "focus"} else "medium", color=text_colour, zorder=4, linespacing=1.18)
        export_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(pdf_path, format="pdf", transparent=False, facecolor=model.theme.canvas)
        fig.savefig(png_path, format="png", dpi=450, transparent=False)
        fig.savefig(preview_path, format="png", dpi=150, transparent=False)
        plt.close(fig)
    except Exception as exc:  # noqa: BLE001
        try:
            plt.close("all")
        except Exception:  # noqa: BLE001
            pass
        severity = "P1" if publication else "P2"
        return [], [_issue(severity, "DIAGRAM_EXPORT_FAILED", f"Could not render PDF/PNG exports: {exc}", "exports")]
    return [pdf_path, png_path, preview_path], []


def write_sidecars(context: BuildContext, model: DiagramModel, issues: list[PublicationIssue], *, backend: str) -> list[Path]:
    """Record design intent and defects outside the diagram canvas."""

    sidecars: list[tuple[Path, str]] = []
    role_summary: dict[str, list[str]] = {}
    for node in model.nodes:
        role_summary.setdefault(node.role, []).append(node.id)
    visual_lines = [
        "# Visual Spec",
        "",
        f"- Figure: `{model.figure_id}`",
        f"- Kind/backend: `{model.kind}` / `{backend}`",
        f"- Claim anchor: `{context.figure['claim_anchor_id']}`",
        f"- Topology/engine: `{model.topology}` / `{model.layout_engine}`.",
        "- Canvas text: short node and edge labels only; the caption is in `caption.md`.",
        f"- Typography: `{model.font_family}`, {model.label_size_pt:g} pt nodes and at least 7 pt edge/lane labels.",
        f"- Visual review status: `{model.review_status}`.",
        "",
        "## Semantic Roles",
        "",
    ]
    if model.kind == "architecture":
        visual_lines.extend(
            [
                "",
                "## Architecture Contract",
                "",
                "- Overview path is represented by explicit stage/rank columns; module detail stays inside node labels.",
                "- Tensor shapes, repeated blocks, attention and residual/skip semantics are editable text/edge metadata.",
                "- Shortcut edges use dashed external routes so the primary tensor path remains unobstructed.",
            ]
        )
    if role_summary:
        visual_lines.extend(f"- `{role}`: {', '.join(ids)}" for role, ids in sorted(role_summary.items()))
    else:
        visual_lines.append("- No renderable nodes were declared.")
    review = _mapping(context.spec.get("visual_review"))
    if review:
        visual_lines.extend(
            [
                "",
                "## Auditable Review",
                "",
                f"- Reviewer: `{_short_text(review.get('reviewer') or 'not recorded')}`",
                f"- Passes: `{review.get('passes', 'not recorded')}`",
                f"- Evidence: `{review.get('evidence', 'not recorded')}`",
                f"- Checks: `{', '.join(str(item) for item in review.get('checks', [])) or 'not recorded'}`",
                f"- Remaining defects: `{', '.join(str(item) for item in review.get('remaining_defects', [])) or 'none'}`",
            ]
        )
    sidecars.append((context.source_dir / "visual-spec.md", "\n".join(visual_lines) + "\n"))

    layout_lines = [
        "# Layout Grid",
        "",
        f"- Profile: `{model.profile_name}`",
        f"- Canvas: {model.width_mm:.1f} mm x {model.height_mm:.1f} mm",
        f"- Direction: `{model.direction}`",
        f"- Topology/engine: `{model.topology}` / `{model.layout_engine}`",
        f"- Structural geometry grid: `{model.grid_mm:g} mm` (node frames, lanes, ports, and route waypoints).",
        f"- Node budget: {len(model.nodes)}/{model.node_budget}",
        "",
        "| Node | shape | lane | rank | order | x mm | y mm | width mm | height mm | ports |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    layout_lines.extend(
        f"| `{node.id}` | `{node.shape}` | `{node.lane or '-'}` | {node.rank if node.rank is not None else '-'} | {node.order if node.order is not None else '-'} | {node.x:.1f} | {node.y:.1f} | {node.width:.1f} | {node.height:.1f} | {', '.join(node.ports) or 'auto'} |"
        for node in model.nodes
    )
    layout_lines.extend(["", "| Edge | source port | target port | corridor | channel | route points mm |", "| --- | --- | --- | --- | --- | --- |"])
    layout_lines.extend(
        f"| `{edge.id}` | `{edge.source_port}` | `{edge.target_port}` | `{edge.corridor}` | {edge.channel_index + 1}/{edge.channel_count} | {' -> '.join(f'({point.x:.1f}, {point.y:.1f})' for point in edge.route_points)} |"
        for edge in model.edges
    )
    sidecars.append((context.source_dir / "layout-grid.md", "\n".join(layout_lines) + "\n"))

    def yaml_quote(value: str) -> str:
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'

    asset_lines = [
        'schema_version: "2"',
        "assets:",
    ]
    if model.assets:
        for asset in model.assets:
            asset_lines.extend(
                [
                    f"  - id: {yaml_quote(asset['id'])}",
                    f"    source: {yaml_quote(asset['source'])}",
                    f"    license: {yaml_quote(asset['license'])}",
                    f"    purpose: {yaml_quote(asset['purpose'])}",
                ]
            )
    else:
        asset_lines.append("  []")
    asset_lines.extend(
        [
            "",
            "# All visual elements are generated from the FigureSpec; no third-party artwork is embedded.",
        ]
    )
    sidecars.append((context.source_dir / "asset-ledger.yaml", "\n".join(asset_lines) + "\n"))

    defect_lines = ["# Defect Log", "", f"- Visual review status: `{model.review_status}`", "- Automatic issues:", ""]
    if issues:
        defect_lines.extend(f"- **{issue.severity}** `{issue.code}`: {issue.message}" for issue in issues)
    else:
        defect_lines.append("- None detected by the backend. Complete rendered visual review before publication.")
    sidecars.append((context.source_dir / "defect-log.md", "\n".join(defect_lines) + "\n"))

    paths: list[Path] = []
    for path, contents in sidecars:
        path.write_text(contents, encoding="utf-8")
        paths.append(path)
    return paths


def copy_svg_export(source_path: Path, export_dir: Path, figure_id: str) -> Path:
    export_path = export_dir / f"{safe_stem(figure_id)}.svg"
    export_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, export_path)
    return export_path


def backend_metadata(model: DiagramModel, sidecars: list[Path], context: BuildContext) -> dict[str, Any]:
    return {
        "diagram": {
            "page_name": model.page_name,
            "canvas_mm": {"width": round(model.width_mm, 3), "height": round(model.height_mm, 3)},
            "font_family": model.font_family,
            "node_count": len(model.nodes),
            "edge_count": len(model.edges),
            "node_budget": model.node_budget,
            "topology": model.topology,
            "layout_engine": model.layout_engine,
            "grid_mm": model.grid_mm,
            "lane_count": len(model.lanes),
            "route_count": len(model.routes),
            "max_parallel_channel_count": max((edge.channel_count for edge in model.edges), default=1),
            "architecture": {
                "stage_count": len({node.stage for node in model.nodes if node.stage}),
                "tensor_annotation_count": sum(bool(node.tensor_shape) for node in model.nodes),
                "repeated_block_count": sum(node.repeat > 1 for node in model.nodes),
                "shortcut_edge_count": sum(edge.kind in {"skip", "residual"} for edge in model.edges),
            } if model.kind == "architecture" else None,
            "visual_review_status": model.review_status,
            "sidecars": [path.relative_to(context.output_dir).as_posix() for path in sidecars],
        },
        "physical_size_mm": {
            "width": round(model.width_mm, 3),
            "height": round(model.height_mm, 3),
        },
        "dpi": {"png": 450, "preview": 150},
        "font": {
            "family": model.font_family,
            "cjk_required": model.cjk_required,
            "cjk_font": model.cjk_font,
        },
        "accessibility": {
            "non_colour_cues": True,
            "cues": ["semantic-shape", "line-style", "arrowhead", "direct-label"],
        },
    }
