"""Manifest-driven checks for reproducible publication figure packages.

The checks in this module deliberately keep their core parsing in the Python
standard library.  That makes an incomplete package auditable even on a
machine without a renderer installed.  Pillow and pypdf are used only when
available to deepen raster and PDF evidence.

The staged static-preflight plus post-render-review approach is a clean-room
implementation informed by the public workflow described in
Will-hxw/drawio-diagram-builder-skill@a922507 (MIT).  No upstream code is
copied here.
"""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET
from typing import Any, Iterable

from .contract import MANIFEST_SCHEMA_VERSION, SCHEMA_VERSION, SUPPORTED_MANIFEST_SCHEMA_VERSIONS, PublicationIssue


QA_VERSION = "2"
SUPPORTED_FIGURE_SCHEMA_VERSIONS = {"1", SCHEMA_VERSION}
MAX_HEIGHT_MM = 170.0
LONG_IN_FIGURE_TEXT_CHARS = 56
EDITABLE_SUFFIXES = {".svg", ".drawio", ".py", ".pptx", ".ppt"}
REQUIRED_SIDECARS = (
    "sources/visual-spec.md",
    "sources/layout-grid.md",
    "sources/asset-ledger.yaml",
    "sources/defect-log.md",
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
HEX_COLOUR_RE = re.compile(r"(?<![\w-])#([0-9a-fA-F]{3,8})(?![\w-])")
NAMED_COLOUR_RE = re.compile(r"(?<![\w-])(red|green|lime)(?![\w-])", re.IGNORECASE)
NUMBER_RE = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")
STYLE_FONT_SIZE_RE = re.compile(r"font-size\s*:\s*([0-9.]+)", re.IGNORECASE)
DRAWIO_FONT_SIZE_RE = re.compile(r"(?:^|;)fontSize=([0-9.]+)(?:;|$)", re.IGNORECASE)
SPEC_PANEL_TYPE_RE = re.compile(r"^\s*type\s*:\s*['\"]?([^#\s'\"]+)", re.MULTILINE)
SPEC_COLOURBAR_RE = re.compile(r"^\s*colorbar_label\s*:\s*(.*?)\s*$", re.MULTILINE)


def _issue(severity: str, code: str, message: str, location: str = "") -> PublicationIssue:
    return PublicationIssue(severity, code, message, location)


def _publication_severity(publication: bool) -> str:
    """Keep a draft actionable without presenting it as submission-ready."""

    return "P1" if publication else "P2"


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _as_mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_package_path(package_dir: Path, value: Any) -> tuple[Path | None, PublicationIssue | None]:
    if not isinstance(value, str) or not value.strip():
        return None, _issue("P0", "MANIFEST_PATH_INVALID", "Manifest paths must be non-empty strings.")
    root = package_dir.resolve()
    candidate = (root / value).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None, _issue(
            "P0",
            "MANIFEST_PATH_ESCAPE",
            "Manifest paths must remain inside the figure package.",
            value,
        )
    return candidate, None


def _manifest_paths(
    package_dir: Path,
    manifest: dict[str, Any],
    field: str,
    issues: list[PublicationIssue],
) -> list[tuple[str, Path]]:
    raw = manifest.get(field, [])
    if not isinstance(raw, list):
        issues.append(_issue("P0", "MANIFEST_FIELD_INVALID", f"manifest.{field} must be a list.", field))
        return []
    result: list[tuple[str, Path]] = []
    for index, value in enumerate(raw):
        path, path_issue = _safe_package_path(package_dir, value)
        if path_issue:
            issues.append(
                PublicationIssue(path_issue.severity, path_issue.code, path_issue.message, f"{field}[{index}]")
            )
            continue
        assert path is not None
        result.append((str(value), path))
    return result


def _check_manifest_shape(manifest: Any, issues: list[PublicationIssue]) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        issues.append(_issue("P0", "MANIFEST_INVALID", "Figure manifest must be a mapping."))
        return {}
    if str(manifest.get("schema_version", "")) not in SUPPORTED_FIGURE_SCHEMA_VERSIONS:
        issues.append(
            _issue("P0", "MANIFEST_SCHEMA_INVALID", f"schema_version must be one of {sorted(SUPPORTED_FIGURE_SCHEMA_VERSIONS)!r}.", "schema_version")
        )
    if str(manifest.get("manifest_schema_version", "1")) not in SUPPORTED_MANIFEST_SCHEMA_VERSIONS:
        issues.append(
            _issue(
                "P0",
                "MANIFEST_SCHEMA_INVALID",
                f"manifest_schema_version must be one of {sorted(SUPPORTED_MANIFEST_SCHEMA_VERSIONS)!r}.",
                "manifest_schema_version",
            )
        )
    figure = manifest.get("figure")
    if not isinstance(figure, dict):
        issues.append(_issue("P0", "MANIFEST_FIGURE_INVALID", "manifest.figure must be a mapping.", "figure"))
    else:
        for field in ("id", "kind", "claim_anchor_id", "caption"):
            if not figure.get(field):
                issues.append(
                    _issue("P0", "MANIFEST_FIGURE_FIELD_MISSING", f"manifest.figure.{field} is required.", f"figure.{field}")
                )
    build = manifest.get("build")
    if not isinstance(build, dict):
        issues.append(_issue("P0", "MANIFEST_BUILD_INVALID", "manifest.build must be a mapping.", "build"))
    else:
        for field in ("profile", "backend"):
            if not build.get(field):
                issues.append(
                    _issue("P1", "MANIFEST_BUILD_FIELD_MISSING", f"manifest.build.{field} is required.", f"build.{field}")
                )
    return manifest


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _packaged_spec_text(package_dir: Path) -> str:
    return _read_text(package_dir / "sources" / "figure.yaml")


def _provenance_issues(package_dir: Path, manifest: dict[str, Any]) -> list[PublicationIssue]:
    """Verify the hashes copied into the manifest rather than trusting paths."""

    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        return [_issue("P1", "PROVENANCE_MISSING", "Manifest provenance with source hashes is required.", "provenance")]
    issues: list[PublicationIssue] = []
    spec_path = package_dir / "sources" / "figure.yaml"
    expected_spec_hash = str(provenance.get("spec_sha256", ""))
    if not expected_spec_hash:
        issues.append(_issue("P1", "PROVENANCE_SPEC_HASH_MISSING", "provenance.spec_sha256 is required.", "provenance.spec_sha256"))
    elif spec_path.is_file():
        actual_spec_hash = sha256(spec_path.read_bytes()).hexdigest()
        if actual_spec_hash != expected_spec_hash:
            issues.append(_issue("P0", "PROVENANCE_SPEC_HASH_MISMATCH", "Packaged FigureSpec hash differs from provenance.", "provenance.spec_sha256"))
    source_records = provenance.get("sources", [])
    if not isinstance(source_records, list):
        issues.append(_issue("P0", "PROVENANCE_SOURCES_INVALID", "provenance.sources must be a list.", "provenance.sources"))
        return issues
    for index, record in enumerate(source_records):
        if not isinstance(record, dict):
            issues.append(_issue("P0", "PROVENANCE_SOURCE_INVALID", "Each provenance source must be a mapping.", f"provenance.sources[{index}]"))
            continue
        packaged = record.get("packaged_path")
        expected = str(record.get("sha256", ""))
        path, path_issue = _safe_package_path(package_dir, packaged)
        if path_issue:
            issues.append(PublicationIssue(path_issue.severity, path_issue.code, path_issue.message, f"provenance.sources[{index}]"))
            continue
        assert path is not None
        if not path.is_file():
            issues.append(_issue("P1", "PROVENANCE_SOURCE_MISSING", "Packaged provenance source is missing.", str(packaged)))
            continue
        if not expected:
            issues.append(_issue("P1", "PROVENANCE_SOURCE_HASH_MISSING", "Each packaged source requires a sha256 hash.", f"provenance.sources[{index}]"))
            continue
        actual = sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            issues.append(_issue("P0", "PROVENANCE_SOURCE_HASH_MISMATCH", "Packaged source hash differs from provenance.", str(packaged)))
    return issues


def _visual_review_status(manifest: dict[str, Any], spec_text: str) -> str:
    candidates = (
        manifest.get("visual_review"),
        _as_mapping(manifest.get("backend_metadata")).get("visual_review"),
    )
    for candidate in candidates:
        if isinstance(candidate, dict) and candidate.get("status"):
            return str(candidate["status"]).strip().lower()
    match = re.search(r"^\s*visual_review\s*:\s*\n(?:[ \t]+.*\n)*?[ \t]+status\s*:\s*([^#\s]+)", spec_text, re.MULTILINE)
    if match:
        return match.group(1).strip("'\"").lower()
    return ""


def _workflow_review_issues(package_dir: Path, manifest: dict[str, Any], publication: bool) -> list[PublicationIssue]:
    """Require auditable final-size review evidence for publication diagrams."""

    figure = _as_mapping(manifest.get("figure"))
    if figure.get("kind") not in {"workflow", "architecture"}:
        return []
    review = _as_mapping(manifest.get("visual_review"))
    if str(review.get("status") or "").strip().lower() != "approved":
        return []
    issues: list[PublicationIssue] = []
    reviewer = review.get("reviewer")
    passes = review.get("passes")
    checks = review.get("checks")
    defects = review.get("remaining_defects")
    evidence = review.get("evidence")
    if not isinstance(reviewer, str) or not reviewer.strip():
        issues.append(_issue("P1", "FLOW_REVIEWER_MISSING", "Approved workflow review requires a named reviewer.", "visual_review.reviewer"))
    # Count completed review passes, not a retry budget. bool is not a count.
    if isinstance(passes, bool) or not isinstance(passes, int) or passes < 1:
        issues.append(_issue("P1", "FLOW_REVIEW_PASSES_INVALID", "Approved workflow review requires a positive integer pass count.", "visual_review.passes"))
    if not isinstance(checks, list) or not checks:
        issues.append(_issue("P1", "FLOW_REVIEW_CHECKS_MISSING", "Approved workflow review requires its completed check list.", "visual_review.checks"))
    if not isinstance(defects, list):
        issues.append(_issue("P1", "FLOW_REVIEW_DEFECT_LOG_MISSING", "Approved workflow review requires remaining_defects metadata.", "visual_review.remaining_defects"))
    elif defects:
        issues.append(_issue(_publication_severity(publication), "FLOW_REVIEW_DEFECTS_OPEN", "Approved workflow review still records unresolved defects.", "visual_review.remaining_defects"))
    evidence_paths = evidence if isinstance(evidence, list) else [evidence]
    if not evidence_paths or not all(isinstance(value, str) and value.strip() for value in evidence_paths):
        issues.append(_issue("P1", "FLOW_REVIEW_EVIDENCE_MISSING", "Approved workflow review requires final-size preview evidence.", "visual_review.evidence"))
    else:
        for value in evidence_paths:
            path, path_issue = _safe_package_path(package_dir, value)
            if path_issue:
                issues.append(PublicationIssue(path_issue.severity, path_issue.code, path_issue.message, "visual_review.evidence"))
            elif path is None or not path.is_file():
                issues.append(_issue("P1", "FLOW_REVIEW_EVIDENCE_MISSING", "Workflow review evidence is absent from the package.", str(value)))
    return issues


def _parse_svg(path: Path) -> tuple[ET.Element | None, list[PublicationIssue]]:
    try:
        return ET.parse(path).getroot(), []
    except (ET.ParseError, OSError) as exc:
        return None, [_issue("P0", "SVG_INVALID", f"SVG could not be parsed: {exc}", str(path))]


def _svg_text_nodes(root: ET.Element) -> list[str]:
    text_nodes: list[str] = []
    for node in root.iter():
        if _local_name(node.tag) not in {"text", "foreignObject"}:
            continue
        value = "".join(node.itertext()).strip()
        if value:
            text_nodes.append(re.sub(r"\s+", " ", value))
    return text_nodes


def _style_value(node: ET.Element, name: str) -> str | None:
    if name in node.attrib:
        return node.attrib[name]
    style = node.attrib.get("style", "")
    match = re.search(rf"(?:^|;)\s*{re.escape(name)}\s*:\s*([^;]+)", style, re.IGNORECASE)
    return match.group(1).strip() if match else None


def _first_number(value: str | None) -> float | None:
    if value is None:
        return None
    match = NUMBER_RE.search(value)
    return float(match.group(0)) if match else None


def _font_size(node: ET.Element) -> float:
    direct = _first_number(_style_value(node, "font-size"))
    if direct and direct > 0:
        return direct
    style = node.attrib.get("style", "")
    match = STYLE_FONT_SIZE_RE.search(style)
    return float(match.group(1)) if match else 10.0


def _estimated_text_width(text: str, font_size: float) -> float:
    units = sum(0.95 if CJK_RE.search(character) else 0.54 for character in text)
    return max(font_size * 0.5, units * font_size)


def _svg_text_boxes(root: ET.Element) -> list[tuple[str, tuple[float, float, float, float]]]:
    boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    for node in root.iter():
        if _local_name(node.tag) != "text" or "transform" in node.attrib:
            continue
        text = re.sub(r"\s+", " ", "".join(node.itertext()).strip())
        if not text:
            continue
        x = _first_number(node.attrib.get("x"))
        y = _first_number(node.attrib.get("y"))
        if x is None or y is None:
            continue
        font_size = _font_size(node)
        # A multiline architecture label is laid out as separate tspans. The
        # old checker estimated the width of the concatenated lines, creating
        # false clipping/overlap P1s even when every individual line fit. Use
        # the widest line and the actual baseline span instead.
        tspans = [child for child in node if _local_name(child.tag) == "tspan"]
        line_texts = [re.sub(r"\s+", " ", "".join(line.itertext()).strip()) for line in tspans if "".join(line.itertext()).strip()]
        width = max((_estimated_text_width(line, font_size) for line in line_texts), default=_estimated_text_width(text, font_size))
        baselines = [_first_number(line.attrib.get("y")) for line in tspans]
        baselines = [value for value in baselines if value is not None]
        if baselines:
            height = max(font_size * 1.2, max(baselines) - min(baselines) + font_size)
            top = min(baselines) - font_size * 0.62
            bottom = max(baselines) + font_size * 0.32
        else:
            height = font_size * 1.2
            top, bottom = y - height, y
        boxes.append((text, (x, top, x + width, bottom)))
    return boxes


def _intersection_area(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> float:
    width = max(0.0, min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
    return width * height


def _polyline_points(path_data: str) -> list[tuple[float, float]]:
    values = [float(value) for value in NUMBER_RE.findall(path_data)]
    if len(values) < 4:
        return []
    points: list[tuple[float, float]] = []
    command = None
    index = 0
    for token in re.findall(r"[MLml]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", path_data):
        if token.upper() in {"M", "L"}:
            command = token.upper()
            continue
        if command in {"M", "L"} and index + 1 < len(values):
            points.append((values[index], values[index + 1]))
            index += 2
    return points


def _orientation(first: tuple[float, float], second: tuple[float, float], third: tuple[float, float]) -> float:
    return (second[0] - first[0]) * (third[1] - first[1]) - (second[1] - first[1]) * (third[0] - first[0])


def _on_segment(first: tuple[float, float], point: tuple[float, float], second: tuple[float, float], tolerance: float = 1e-6) -> bool:
    return min(first[0], second[0]) - tolerance <= point[0] <= max(first[0], second[0]) + tolerance and min(first[1], second[1]) - tolerance <= point[1] <= max(first[1], second[1]) + tolerance


def _segments_intersect(first: tuple[float, float], second: tuple[float, float], third: tuple[float, float], fourth: tuple[float, float]) -> bool:
    values = (_orientation(first, second, third), _orientation(first, second, fourth), _orientation(third, fourth, first), _orientation(third, fourth, second))
    if values[0] == values[1] == values[2] == values[3] == 0:
        return _on_segment(first, third, second) or _on_segment(first, fourth, second) or _on_segment(third, first, fourth) or _on_segment(third, second, fourth)
    return (values[0] * values[1] <= 0) and (values[2] * values[3] <= 0)


def _point_in_box(point: tuple[float, float], box: tuple[float, float, float, float], tolerance: float = 1e-6) -> bool:
    return box[0] + tolerance < point[0] < box[2] - tolerance and box[1] + tolerance < point[1] < box[3] - tolerance


def _segment_penetrates_box(first: tuple[float, float], second: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    if _point_in_box(first, box) or _point_in_box(second, box):
        return True
    corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    return any(_segments_intersect(first, second, corners[index], corners[(index + 1) % 4]) for index in range(4))


def _polyline_length(points: list[tuple[float, float]]) -> float:
    return sum(((second[0] - first[0]) ** 2 + (second[1] - first[1]) ** 2) ** 0.5 for first, second in zip(points, points[1:]))


def _svg_flow_geometry_issues(root: ET.Element, path: Path) -> list[PublicationIssue]:
    """Check route geometry that ordinary SVG text/overflow QA cannot see."""

    issues: list[PublicationIssue] = []
    topology = str(root.attrib.get("data-topology", "")).strip().lower()
    node_boxes: dict[str, tuple[float, float, float, float]] = {}
    node_shapes: dict[str, str] = {}
    node_ranks: dict[str, int] = {}
    node_lanes: dict[str, str] = {}
    lane_boxes: dict[str, tuple[float, float, float, float]] = {}
    for element in root.iter():
        group_id = element.attrib.get("data-group-id")
        if group_id and _local_name(element.tag) == "rect":
            x, y = _first_number(element.attrib.get("x")), _first_number(element.attrib.get("y"))
            width, height = _first_number(element.attrib.get("width")), _first_number(element.attrib.get("height"))
            if None not in {x, y, width, height}:
                lane_boxes[group_id] = (float(x), float(y), float(x + width), float(y + height))
        node_id = element.attrib.get("data-node-id")
        if not node_id:
            continue
        if element.attrib.get("data-lane"):
            node_lanes[node_id] = element.attrib["data-lane"]
        if element.attrib.get("data-node-shape"):
            node_shapes[node_id] = element.attrib["data-node-shape"]
        if _local_name(element.tag) == "rect":
            x, y = _first_number(element.attrib.get("x")), _first_number(element.attrib.get("y"))
            width, height = _first_number(element.attrib.get("width")), _first_number(element.attrib.get("height"))
            if None not in {x, y, width, height}:
                node_boxes[node_id] = (float(x), float(y), float(x + width), float(y + height))
        elif _local_name(element.tag) == "polygon":
            values = [float(number) for number in NUMBER_RE.findall(element.attrib.get("points", ""))]
            if len(values) >= 6:
                xs, ys = values[::2], values[1::2]
                node_boxes[node_id] = (min(xs), min(ys), max(xs), max(ys))
        elif _local_name(element.tag) == "path":
            # Document nodes are intentionally emitted as editable SVG paths
            # rather than rectangles.  Their command coordinates still give
            # a conservative bounding box for lane and collision QA.
            values = [float(number) for number in NUMBER_RE.findall(element.attrib.get("d", ""))]
            if len(values) >= 4:
                xs, ys = values[::2], values[1::2]
                node_boxes[node_id] = (min(xs), min(ys), max(xs), max(ys))
        if element.attrib.get("data-node-rank") is not None:
            try:
                node_ranks[node_id] = int(element.attrib["data-node-rank"])
            except ValueError:
                pass

    edge_records: list[dict[str, Any]] = []
    label_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    for element in root.iter():
        edge_id = element.attrib.get("data-edge-id")
        if edge_id and _local_name(element.tag) == "path":
            points = _polyline_points(element.attrib.get("d", ""))
            if len(points) < 2:
                issues.append(_issue("P1", "SVG_EDGE_ROUTE_MISSING", "Every workflow edge must contain a routed polyline.", f"{path}:{edge_id}"))
                continue
            if _polyline_length(points) < 3.0 or sum(((second[0] - first[0]) ** 2 + (second[1] - first[1]) ** 2) ** 0.5 for first, second in zip(points[-2:], points[-1:])) < 2.0:
                issues.append(_issue("P1", "SVG_EDGE_TERMINAL_TOO_SHORT", "Workflow edge terminal run is too short for a reliable arrowhead.", f"{path}:{edge_id}"))
            edge_records.append({"id": edge_id, "source": element.attrib.get("data-edge-source", ""), "target": element.attrib.get("data-edge-target", ""), "kind": element.attrib.get("data-edge-kind", "success"), "source_port": element.attrib.get("data-source-port", ""), "target_port": element.attrib.get("data-target-port", ""), "points": points})
        if element.attrib.get("data-edge-label"):
            for child in element:
                if _local_name(child.tag) == "rect":
                    x, y = _first_number(child.attrib.get("x")), _first_number(child.attrib.get("y"))
                    width, height = _first_number(child.attrib.get("width")), _first_number(child.attrib.get("height"))
                    if None not in {x, y, width, height}:
                        label_boxes.append((element.attrib["data-edge-label"], (float(x), float(y), float(x + width), float(y + height))))

    if topology == "swimlane":
        for node_id, lane in node_lanes.items():
            box = node_boxes.get(node_id)
            lane_box = lane_boxes.get(lane)
            if box is None or lane_box is None:
                issues.append(_issue("P1", "SVG_LANE_DECLARATION_INVALID", f"Node {node_id} does not resolve to a declared swimlane.", str(path)))
            elif not (lane_box[0] <= box[0] and lane_box[1] <= box[1] and lane_box[2] >= box[2] and lane_box[3] >= box[3]):
                issues.append(_issue("P1", "SVG_NODE_OUTSIDE_LANE", f"Node {node_id} extends outside its declared swimlane {lane}.", str(path)))

    # Overflow is not enough: readable publication labels need a clear inset
    # from their semantic outline.  Document curves and decision diamonds
    # have smaller usable interiors than their bounding boxes.
    for element in root.iter():
        node_id = element.attrib.get("data-node-label-for")
        if not node_id or node_id not in node_boxes or _local_name(element.tag) != "text":
            continue
        box = node_boxes[node_id]
        shape = node_shapes.get(node_id, "process")
        font_size = _font_size(element)
        tspans = [child for child in element if _local_name(child.tag) == "tspan"]
        lines = tspans or [element]
        text_left = min((_first_number(line.attrib.get("x")) or _first_number(element.attrib.get("x")) or 0.0) for line in lines)
        text_right = max(((_first_number(line.attrib.get("x")) or _first_number(element.attrib.get("x")) or 0.0) + _estimated_text_width("".join(line.itertext()).strip(), font_size)) for line in lines)
        baselines = [(_first_number(line.attrib.get("y")) or _first_number(element.attrib.get("y")) or 0.0) for line in lines]
        text_top = min(baselines) - font_size * 0.62
        text_bottom = max(baselines) + font_size * 0.32
        inset_x, inset_top, inset_bottom = 2.4, 2.4, 2.4
        if shape == "document":
            inset_bottom = 4.0
        elif shape == "decision":
            # At the diamond's centre the horizontal span is widest; use a
            # modest physical inset and evaluate the actual text box rather
            # than rejecting every legitimate one-line decision label.
            inset_x = 3.0
            inset_top = inset_bottom = 2.6
        inner = (box[0] + inset_x, box[1] + inset_top, box[2] - inset_x, box[3] - inset_bottom)
        if text_left < inner[0] or text_right > inner[2] or text_top < inner[1] or text_bottom > inner[3]:
            # Keep this visible in package QA, while publication blocking is
            # reserved for actual overlap/overflow. The raster review is the
            # authoritative check for semantic outlines with curved or
            # diamond interiors.
            issues.append(_issue("P2", "SVG_NODE_TEXT_CLEARANCE", f"Node {node_id} label is close to the required inner clearance for its {shape} outline.", str(path)))

    port_edges: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for element in root.iter():
        edge_id = element.attrib.get("data-edge-id")
        if edge_id and _local_name(element.tag) == "path":
            record = next((item for item in edge_records if item["id"] == edge_id), None)
            if record is None:
                continue
            for endpoint, port in ((record["source"], record["source_port"] or "auto"), (record["target"], record["target_port"] or "auto")):
                port_edges.setdefault((endpoint, port), []).append(record)
    for (node_id, port), records in port_edges.items():
        count = len(records)
        if count < 3 or node_id not in node_boxes:
            continue
        box = node_boxes[node_id]
        coordinates: list[float] = []
        for record in records:
            point = record["points"][0] if record["source"] == node_id else record["points"][-1]
            coordinates.append(point[0] if port in {"top", "bottom"} else point[1])
        coordinates.sort()
        min_separation = min((b - a for a, b in zip(coordinates, coordinates[1:])), default=float("inf"))
        extent = (box[2] - box[0]) if port in {"top", "bottom"} else (box[3] - box[1])
        required = max(3.0, min(5.0, extent * 0.14))
        if min_separation < required:
            issues.append(_issue("P1", "SVG_PORT_CROWDING", f"Node {node_id} has {count} relationships on port {port} with only {min_separation:.1f} mm between adjacent terminals.", str(path)))

    # A route can be technically non-intersecting yet still unreadable when
    # parallel rank-gap channels collapse onto one another.  Check the
    # interior orthogonal segments, not only endpoints and crossings.
    for index, first in enumerate(edge_records):
        for second in edge_records[index + 1 :]:
            first_segments = list(zip(first["points"], first["points"][1:]))
            second_segments = list(zip(second["points"], second["points"][1:]))
            for a, b in first_segments:
                for c, d in second_segments:
                    # Shared endpoints are allowed, but a duplicated
                    # interior segment is never a meaningful fan-out/fan-in
                    # representation.  Detect exact collinear overlap before
                    # the looser parallel-clearance check below.
                    if abs(a[1] - b[1]) < 0.01 and abs(c[1] - d[1]) < 0.01 and abs(a[1] - c[1]) < 0.01:
                        overlap = min(max(a[0], b[0]), max(c[0], d[0])) - max(min(a[0], b[0]), min(c[0], d[0]))
                        if overlap > 1.0:
                            issues.append(_issue("P1", "SVG_ROUTE_SEGMENT_OVERLAP", f"Edges {first['id']} and {second['id']} share an overlapping horizontal route segment.", str(path)))
                            break
                    if abs(a[0] - b[0]) < 0.01 and abs(c[0] - d[0]) < 0.01 and abs(a[0] - c[0]) < 0.01:
                        overlap = min(max(a[1], b[1]), max(c[1], d[1])) - max(min(a[1], b[1]), min(c[1], d[1]))
                        if overlap > 1.0:
                            issues.append(_issue("P1", "SVG_ROUTE_SEGMENT_OVERLAP", f"Edges {first['id']} and {second['id']} share an overlapping vertical route segment.", str(path)))
                            break
                    if {first["source"], first["target"]} & {second["source"], second["target"]}:
                        continue
                    if abs(a[1] - b[1]) < 0.01 and abs(c[1] - d[1]) < 0.01 and abs(a[1] - c[1]) < 2.0:
                        if max(min(a[0], b[0]), min(c[0], d[0])) < min(max(a[0], b[0]), max(c[0], d[0])) - 1.0:
                            issues.append(_issue("P1", "SVG_PARALLEL_ROUTE_CROWDING", f"Edges {first['id']} and {second['id']} run in parallel with less than 2.0 mm clearance.", str(path)))
                            break
                    if abs(a[0] - b[0]) < 0.01 and abs(c[0] - d[0]) < 0.01 and abs(a[0] - c[0]) < 2.0:
                        if max(min(a[1], b[1]), min(c[1], d[1])) < min(max(a[1], b[1]), max(c[1], d[1])) - 1.0:
                            issues.append(_issue("P1", "SVG_PARALLEL_ROUTE_CROWDING", f"Edges {first['id']} and {second['id']} run in parallel with less than 2.0 mm clearance.", str(path)))
                            break
                else:
                    continue
                break

    for edge in edge_records:
        for first, second in zip(edge["points"], edge["points"][1:]):
            for node_id, box in node_boxes.items():
                if node_id in {edge["source"], edge["target"]}:
                    continue
                if _segment_penetrates_box(first, second, box):
                    issues.append(_issue("P1", "SVG_EDGE_NODE_PENETRATION", f"Edge {edge['id']} penetrates node {node_id}.", str(path)))
                    break
    for index, first in enumerate(edge_records):
        for second in edge_records[index + 1 :]:
            if {first["source"], first["target"]} & {second["source"], second["target"]}:
                continue
            if any(_segments_intersect(a, b, c, d) for a, b in zip(first["points"], first["points"][1:]) for c, d in zip(second["points"], second["points"][1:])):
                issues.append(_issue("P1", "SVG_EDGE_EDGE_CROSSING", f"Edges {first['id']} and {second['id']} cross.", str(path)))
    for label_id, label_box in label_boxes:
        for node_id, node_box in node_boxes.items():
            if _intersection_area(label_box, node_box) > 0:
                issues.append(_issue("P1", "SVG_EDGE_LABEL_NODE_COLLISION", f"Edge label {label_id} collides with node {node_id}.", str(path)))
        for edge in edge_records:
            if edge["id"] == label_id:
                continue
            if any(_segment_penetrates_box(first, second, label_box) for first, second in zip(edge["points"], edge["points"][1:])):
                issues.append(_issue("P1", "SVG_EDGE_LABEL_COLLISION", f"Edge label {label_id} collides with another route.", str(path)))
    for edge in edge_records:
        if topology != "hub_spoke" and edge["source"] in node_ranks and edge["target"] in node_ranks and node_ranks[edge["target"]] <= node_ranks[edge["source"]] and edge["kind"] != "feedback":
            issues.append(_issue("P1", "SVG_REVERSE_FLOW", f"Non-feedback edge {edge['id']} points against the declared rank direction.", str(path)))
    return issues


def _svg_geometry_issues(root: ET.Element, path: Path) -> list[PublicationIssue]:
    issues: list[PublicationIssue] = []
    view_box = [_first_number(value) for value in root.attrib.get("viewBox", "").replace(",", " ").split()]
    boxes = _svg_text_boxes(root)
    if len(view_box) == 4 and all(value is not None for value in view_box):
        left, top, width, height = (float(value) for value in view_box)
        right, bottom = left + width, top + height
        for text, box in boxes:
            if box[0] < left - 1 or box[1] < top - 1 or box[2] > right + 1 or box[3] > bottom + 1:
                issues.append(
                    _issue("P1", "SVG_TEXT_CLIPPED", f"Text appears outside the SVG viewBox: {text[:50]!r}.", str(path))
                )
                break
    for index, (text, box) in enumerate(boxes):
        first_area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        for other_text, other_box in boxes[index + 1 :]:
            second_area = max(1.0, (other_box[2] - other_box[0]) * (other_box[3] - other_box[1]))
            if _intersection_area(box, other_box) / min(first_area, second_area) >= 0.68:
                issues.append(
                    _issue(
                        "P1",
                        "SVG_TEXT_OVERLAP",
                        f"Text boxes substantially overlap: {text[:28]!r} and {other_text[:28]!r}.",
                        str(path),
                    )
                )
                return issues
    return issues


def _svg_colours(path: Path) -> set[tuple[int, int, int]]:
    text = _read_text(path)
    colours: set[tuple[int, int, int]] = set()
    for raw in HEX_COLOUR_RE.findall(text):
        value = raw
        if len(value) in {3, 4}:
            value = "".join(character * 2 for character in value[:3])
        elif len(value) in {6, 8}:
            value = value[:6]
        else:
            continue
        try:
            colours.add(tuple(int(value[index : index + 2], 16) for index in (0, 2, 4)))
        except ValueError:
            continue
    for value in NAMED_COLOUR_RE.findall(text):
        colours.add({"red": (255, 0, 0), "green": (0, 128, 0), "lime": (0, 255, 0)}[value.lower()])
    return colours


def _drawio_value(value: str) -> str:
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
    return re.sub(r"<[^>]+>", "", value).strip()


def _drawio_number(value: str | None, default: float = 0.0) -> float:
    parsed = _first_number(value)
    return parsed if parsed is not None else default


def _drawio_issues(path: Path) -> list[PublicationIssue]:
    """Run conservative geometry preflight on an editable Draw.io XML source."""

    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        return [_issue("P0", "DRAWIO_INVALID", f"Draw.io XML could not be parsed: {exc}", str(path))]
    cells = [node for node in root.iter() if _local_name(node.tag) == "mxCell"]
    ids = {str(cell.attrib.get("id")) for cell in cells if cell.attrib.get("id")}
    issues: list[PublicationIssue] = []
    vertices: list[tuple[str, tuple[float, float, float, float], str, bool]] = []
    edge_records: list[dict[str, Any]] = []
    for cell in cells:
        cell_id = str(cell.attrib.get("id", ""))
        source, target = cell.attrib.get("source"), cell.attrib.get("target")
        if source and source not in ids:
            issues.append(_issue("P1", "DRAWIO_EDGE_SOURCE_MISSING", f"Edge source {source!r} is not a known cell.", f"{path}:{cell_id}"))
        if target and target not in ids:
            issues.append(_issue("P1", "DRAWIO_EDGE_TARGET_MISSING", f"Edge target {target!r} is not a known cell.", f"{path}:{cell_id}"))
        if cell.attrib.get("edge") == "1" and source and target:
            geometry = next((node for node in cell if _local_name(node.tag) == "mxGeometry"), None)
            points: list[tuple[float, float]] = []
            if geometry is not None:
                array = next((node for node in geometry if _local_name(node.tag) == "Array" and node.attrib.get("as") == "points"), None)
                if array is not None:
                    for point in array:
                        if _local_name(point.tag) == "mxPoint":
                            points.append((_drawio_number(point.attrib.get("x")), _drawio_number(point.attrib.get("y"))))
            edge_records.append({
                "id": cell_id,
                "source": source.removeprefix("node_"),
                "target": target.removeprefix("node_"),
                "points": points,
                "style": cell.attrib.get("style", ""),
                "geometry": geometry,
            })
        if cell.attrib.get("vertex") != "1":
            continue
        geometry = next((node for node in cell if _local_name(node.tag) == "mxGeometry"), None)
        if geometry is None:
            continue
        x = _drawio_number(geometry.attrib.get("x"))
        y = _drawio_number(geometry.attrib.get("y"))
        width = _drawio_number(geometry.attrib.get("width"))
        height = _drawio_number(geometry.attrib.get("height"))
        if width <= 0 or height <= 0:
            issues.append(_issue("P1", "DRAWIO_GEOMETRY_INVALID", "Vertex geometry must have positive width and height.", f"{path}:{cell_id}"))
            continue
        style = cell.attrib.get("style", "")
        font_match = DRAWIO_FONT_SIZE_RE.search(style)
        font_size = float(font_match.group(1)) if font_match else 10.0
        if font_size < 7:
            issues.append(_issue("P1", "DRAWIO_FONT_TOO_SMALL", f"Draw.io font size {font_size:g} is below 7 pt.", f"{path}:{cell_id}"))
        value = _drawio_value(str(cell.attrib.get("value", "")))
        lines = value.splitlines() or [""]
        if value:
            longest = max(len(line) for line in lines)
            estimated_width = max(1.0, longest * font_size * 0.55)
            estimated_height = max(1.0, len(lines) * font_size * 1.35)
            if estimated_width > width * 1.5 or estimated_height > height * 1.5:
                issues.append(_issue("P1", "DRAWIO_TEXT_OVERFLOW", "Draw.io label is very likely to overflow its vertex.", f"{path}:{cell_id}"))
            elif estimated_width > width * 1.1 or estimated_height > height * 1.1:
                issues.append(_issue("P2", "DRAWIO_TEXT_OVERFLOW_RISK", "Draw.io label may be tight in its vertex; inspect the preview.", f"{path}:{cell_id}"))
        style_lower = style.lower()
        is_container = (
            "swimlane" in style_lower
            or re.search(r"(?:^|;)container=1(?:;|$)", style_lower) is not None
            or cell_id.startswith("group_")
        )
        vertices.append((cell_id, (x, y, x + width, y + height), str(cell.attrib.get("parent", "")), is_container))
    graph = next((node for node in root.iter() if _local_name(node.tag) == "mxGraphModel"), None)
    if graph is not None:
        page_width = _drawio_number(graph.attrib.get("pageWidth"), 0)
        page_height = _drawio_number(graph.attrib.get("pageHeight"), 0)
        if page_width > 0 and page_height > 0:
            for cell_id, box, _, _ in vertices:
                if box[0] < -1 or box[1] < -1 or box[2] > page_width + 1 or box[3] > page_height + 1:
                    issues.append(_issue("P1", "DRAWIO_GEOMETRY_CLIPPED", "Vertex geometry extends outside the Draw.io page.", f"{path}:{cell_id}"))
                    break
    for index, (first_id, first, first_parent, first_container) in enumerate(vertices):
        if first_container:
            continue
        for second_id, second, second_parent, second_container in vertices[index + 1 :]:
            if second_container or first_parent == second_id or second_parent == first_id:
                continue
            if _intersection_area(first, second) > 0:
                issues.append(_issue("P1", "DRAWIO_VERTEX_OVERLAP", f"Non-container vertices overlap: {first_id} and {second_id}.", str(path)))
                return issues
    # Vertex geometry is local to its parent swimlane in Draw.io. Resolve the
    # parent chain before comparing root-layer edge waypoints; otherwise a
    # perfectly valid cross-lane route is falsely reported as penetrating a
    # node whose local y coordinate happens to match the route.
    raw_vertices = {cell_id: (box, parent, container) for cell_id, box, parent, container in vertices}
    absolute_boxes: dict[str, tuple[float, float, float, float]] = {}
    def _absolute(cell_id: str, trail: set[str] | None = None) -> tuple[float, float, float, float]:
        if cell_id in absolute_boxes:
            return absolute_boxes[cell_id]
        trail = trail or set()
        if cell_id in trail or cell_id not in raw_vertices:
            return raw_vertices[cell_id][0]
        box, parent, _ = raw_vertices[cell_id]
        if parent in raw_vertices:
            parent_box = _absolute(parent, trail | {cell_id})
            dx, dy = parent_box[0], parent_box[1]
            resolved = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
        else:
            resolved = box
        absolute_boxes[cell_id] = resolved
        return resolved
    for cell_id in raw_vertices:
        _absolute(cell_id)
    vertex_boxes = {cell_id.removeprefix("node_"): box for cell_id, box in absolute_boxes.items() if not raw_vertices[cell_id][2]}
    for edge in edge_records:
        if not edge["points"]:
            issues.append(_issue("P1", "DRAWIO_EDGE_ROUTE_MISSING", "Every workflow edge must contain explicit mxGeometry route points.", f"{path}:{edge['id']}"))
            continue
        source_box = vertex_boxes.get(edge["source"])
        target_box = vertex_boxes.get(edge["target"])
        if source_box is None or target_box is None:
            continue
        # Draw.io stores only intermediate points; validate explicit points
        # against the declared source/target boxes when present.
        for point in edge["points"]:
            for node_id, box in vertex_boxes.items():
                if node_id in {edge["source"], edge["target"]}:
                    continue
                if _point_in_box(point, box, tolerance=0.15):
                    issues.append(_issue("P1", "DRAWIO_ROUTE_NODE_PENETRATION", f"Edge {edge['id']} route point penetrates node {node_id}.", str(path)))
                    break
        style = edge["style"].lower()
        if "edgestyle=orthogonaledgestyle" not in style:
            issues.append(_issue("P1", "DRAWIO_EDGE_NOT_ORTHOGONAL", f"Edge {edge['id']} must use orthogonalEdgeStyle.", str(path)))
        if not re.search(r"(?:^|;)exitx=", style) or not re.search(r"(?:^|;)entryx=", style):
            issues.append(_issue("P1", "DRAWIO_PORTS_MISSING", f"Edge {edge['id']} lacks explicit source/target port fractions.", str(path)))
        if len(edge["points"]) >= 2:
            for first_point, second_point in zip(edge["points"], edge["points"][1:]):
                for node_id, box in vertex_boxes.items():
                    if node_id in {edge["source"], edge["target"]}:
                        continue
                    if _segment_penetrates_box(first_point, second_point, box):
                        issues.append(_issue("P1", "DRAWIO_ROUTE_NODE_PENETRATION", f"Edge {edge['id']} route crosses node {node_id}.", str(path)))
                        break
    for index, first in enumerate(edge_records):
        for second in edge_records[index + 1 :]:
            if {first["source"], first["target"]} & {second["source"], second["target"]}:
                continue
            first_points, second_points = first["points"], second["points"]
            if any(_segments_intersect(a, b, c, d) for a, b in zip(first_points, first_points[1:]) for c, d in zip(second_points, second_points[1:])):
                issues.append(_issue("P1", "DRAWIO_EDGE_EDGE_CROSSING", f"Edges {first['id']} and {second['id']} cross.", str(path)))
    return issues


def _relative_luminance(colour: tuple[int, int, int]) -> float:
    def channel(value: int) -> float:
        normalized = value / 255.0
        return normalized / 12.92 if normalized <= 0.04045 else ((normalized + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(value) for value in colour)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _is_red(colour: tuple[int, int, int]) -> bool:
    red, green, blue = colour
    return red >= 100 and red > green * 1.25 and red > blue * 1.2


def _is_green(colour: tuple[int, int, int]) -> bool:
    red, green, blue = colour
    return green >= 90 and green > red * 1.15 and green > blue * 1.08


def _has_noncolour_cue(spec_text: str, manifest: dict[str, Any]) -> bool:
    accessibility = _as_mapping(_as_mapping(manifest.get("backend_metadata")).get("accessibility"))
    if accessibility.get("non_colour_cues") is True:
        return True
    if re.search(
        r"(?:grayscale_hatches\s*:\s*true|(?:marker|hatch|line_style|direct_label|non_color_cue)s?\s*:)",
        spec_text,
        re.IGNORECASE,
    ):
        return True
    if re.search(r"grayscale_hatches\s*:\s*false", spec_text, re.IGNORECASE):
        return False
    metadata = _as_mapping(manifest.get("backend_metadata"))
    panel_types = {str(item).lower().replace("-", "_") for item in metadata.get("panel_types", []) if item}
    # The local renderer supplies hatches, marker shapes, or line styles for
    # these primitive families unless a spec explicitly disables them above.
    return str(_as_mapping(manifest.get("build")).get("backend", "")) == "matplotlib" and bool(
        panel_types & {"grouped_bar", "benchmark", "trend", "scatter", "dot_summary", "ablation"}
    )


def _colour_accessibility_issues(
    colours: set[tuple[int, int, int]], spec_text: str, manifest: dict[str, Any], publication: bool
) -> list[PublicationIssue]:
    issues: list[PublicationIssue] = []
    metadata = _as_mapping(manifest.get("backend_metadata"))
    panel_types = {str(value).lower().replace("-", "_") for value in metadata.get("panel_types", []) if value}
    saturated = [colour for colour in colours if max(colour) - min(colour) >= 45 and 20 < sum(colour) < 735]
    red_colours = [colour for colour in colours if _is_red(colour)]
    green_colours = [colour for colour in colours if _is_green(colour)]
    has_cue = _has_noncolour_cue(spec_text, manifest)
    if red_colours and green_colours:
        if not has_cue:
            issues.append(
                _issue(
                    _publication_severity(publication),
                    "RED_GREEN_ONLY_SEMANTICS",
                    "Red/green semantic colours need a non-colour cue such as marker, line style, hatch, or direct label.",
                    "colour",
                )
            )
        if any(abs(_relative_luminance(red) - _relative_luminance(green)) < 0.08 for red in red_colours for green in green_colours):
            issues.append(
                _issue(
                    "P2",
                    "LOW_GRAYSCALE_SEPARATION",
                    "At least one red/green pair has weak grayscale luminance separation; inspect the grayscale preview.",
                    "colour",
                )
            )
    elif str(_as_mapping(manifest.get("figure")).get("kind", "")) == "quantitative" and len(saturated) >= 2 and "heatmap" not in panel_types and not has_cue:
        issues.append(
            _issue(
                _publication_severity(publication),
                "COLOUR_ONLY_ENCODING",
                "Categorical quantitative colours require a non-colour cue such as marker, line style, hatch, or direct label.",
                "colour",
            )
        )
    if len(saturated) >= 2 and "heatmap" not in panel_types:
        for index, first in enumerate(saturated):
            if any(abs(_relative_luminance(first) - _relative_luminance(second)) < 0.06 for second in saturated[index + 1 :]):
                issues.append(
                    _issue(
                        "P2",
                        "LOW_GRAYSCALE_SEPARATION",
                        "At least two semantic colours have weak grayscale luminance separation; inspect the grayscale preview.",
                        "colour",
                    )
                )
                break
    return issues


def read_png_metadata(path: Path) -> dict[str, float | int | None]:
    """Read PNG size and pHYs DPI metadata without requiring Pillow."""

    try:
        with path.open("rb") as handle:
            if handle.read(8) != PNG_SIGNATURE:
                raise ValueError("not a PNG file")
            width: int | None = None
            height: int | None = None
            x_dpi: float | None = None
            y_dpi: float | None = None
            while True:
                length_raw = handle.read(4)
                if not length_raw:
                    break
                if len(length_raw) != 4:
                    raise ValueError("truncated PNG chunk length")
                length = struct.unpack(">I", length_raw)[0]
                chunk_type = handle.read(4)
                data = handle.read(length)
                crc = handle.read(4)
                if len(chunk_type) != 4 or len(data) != length or len(crc) != 4:
                    raise ValueError("truncated PNG chunk")
                if chunk_type == b"IHDR":
                    if length != 13:
                        raise ValueError("invalid PNG IHDR")
                    width, height = struct.unpack(">II", data[:8])
                elif chunk_type == b"pHYs" and length == 9:
                    x_ppm, y_ppm, unit = struct.unpack(">IIB", data)
                    if unit == 1:
                        x_dpi = x_ppm * 0.0254
                        y_dpi = y_ppm * 0.0254
                elif chunk_type == b"IEND":
                    break
    except OSError as exc:
        raise ValueError(str(exc)) from exc
    if not width or not height:
        raise ValueError("PNG has no valid IHDR")
    return {"width_px": width, "height_px": height, "dpi_x": x_dpi, "dpi_y": y_dpi}


def _physical_size(metadata: dict[str, Any], issues: list[PublicationIssue]) -> tuple[float, float] | None:
    raw = metadata.get("physical_size_mm")
    if not isinstance(raw, dict):
        issues.append(
            _issue("P1", "PHYSICAL_SIZE_MISSING", "backend_metadata.physical_size_mm is required for package QA.")
        )
        return None
    try:
        width = float(raw["width"])
        height = float(raw["height"])
    except (KeyError, TypeError, ValueError):
        issues.append(
            _issue("P1", "PHYSICAL_SIZE_INVALID", "physical_size_mm requires positive width and height.", "backend_metadata.physical_size_mm")
        )
        return None
    if width <= 0 or height <= 0:
        issues.append(
            _issue("P1", "PHYSICAL_SIZE_INVALID", "physical_size_mm requires positive width and height.", "backend_metadata.physical_size_mm")
        )
        return None
    if height > MAX_HEIGHT_MM + 0.01:
        issues.append(
            _issue("P1", "HEIGHT_EXCEEDS_LIMIT", f"Final height {height:g} mm exceeds {MAX_HEIGHT_MM:g} mm.", "backend_metadata.physical_size_mm")
        )
    return width, height


def _expected_dpi(metadata: dict[str, Any], preview: bool) -> float:
    raw = _as_mapping(metadata.get("dpi"))
    key = "preview" if preview else "png"
    try:
        return float(raw.get(key, 150 if preview else 450))
    except (TypeError, ValueError):
        return 150.0 if preview else 450.0


def _png_issues(
    png_paths: list[tuple[str, Path]], metadata: dict[str, Any], physical_size: tuple[float, float] | None
) -> list[PublicationIssue]:
    issues: list[PublicationIssue] = []
    for relative, path in png_paths:
        preview = "preview" in path.name.lower()
        try:
            png = read_png_metadata(path)
        except ValueError as exc:
            issues.append(_issue("P0", "PNG_INVALID", f"PNG could not be read: {exc}", relative))
            continue
        expected_dpi = _expected_dpi(metadata, preview)
        dpi_x, dpi_y = png["dpi_x"], png["dpi_y"]
        if dpi_x is None or dpi_y is None:
            issues.append(_issue("P1", "PNG_DPI_MISSING", "PNG pHYs DPI metadata is required.", relative))
            continue
        if abs(float(dpi_x) - expected_dpi) > max(2.0, expected_dpi * 0.02) or abs(float(dpi_y) - expected_dpi) > max(2.0, expected_dpi * 0.02):
            issues.append(
                _issue(
                    "P1",
                    "PNG_DPI_INCORRECT",
                    f"Expected {expected_dpi:g} DPI, found {dpi_x:.1f} x {dpi_y:.1f} DPI.",
                    relative,
                )
            )
        if physical_size:
            actual_width = float(png["width_px"]) / float(dpi_x) * 25.4
            actual_height = float(png["height_px"]) / float(dpi_y) * 25.4
            expected_width, expected_height = physical_size
            if abs(actual_width - expected_width) > 1.2 or abs(actual_height - expected_height) > 1.2:
                issues.append(
                    _issue(
                        "P1",
                        "PNG_PHYSICAL_SIZE_INCORRECT",
                        f"Raster size is {actual_width:.1f} x {actual_height:.1f} mm; expected {expected_width:.1f} x {expected_height:.1f} mm.",
                        relative,
                    )
                )
    return issues


def _dereference_pdf(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def pdf_font_evidence(path: Path) -> dict[str, Any]:
    """Return conservative PDF font evidence using pypdf when installed."""

    try:
        from pypdf import PdfReader
    except ImportError:
        return {"available": False, "reason": "pypdf is not installed", "fonts": []}
    try:
        reader = PdfReader(str(path))
        fonts: set[str] = set()
        for page in reader.pages:
            resources = _dereference_pdf(page.get("/Resources"))
            if not isinstance(resources, dict):
                continue
            font_map = _dereference_pdf(resources.get("/Font"))
            if not isinstance(font_map, dict):
                continue
            for raw_font in font_map.values():
                font = _dereference_pdf(raw_font)
                if not isinstance(font, dict):
                    continue
                base_font = font.get("/BaseFont")
                if base_font:
                    fonts.add(str(base_font).lstrip("/"))
                descendants = _dereference_pdf(font.get("/DescendantFonts"))
                if isinstance(descendants, list):
                    for descendant in descendants:
                        descendant = _dereference_pdf(descendant)
                        if isinstance(descendant, dict) and descendant.get("/BaseFont"):
                            fonts.add(str(descendant["/BaseFont"]).lstrip("/"))
        return {"available": True, "fonts": sorted(fonts), "pages": len(reader.pages)}
    except Exception as exc:  # noqa: BLE001 - malformed PDFs are QA data, not a crash.
        return {"available": True, "reason": str(exc), "fonts": []}


def _pdf_issues(pdf_paths: list[tuple[str, Path]], publication: bool) -> list[PublicationIssue]:
    issues: list[PublicationIssue] = []
    for relative, path in pdf_paths:
        evidence = pdf_font_evidence(path)
        if not evidence.get("available"):
            issues.append(
                _issue(
                    _publication_severity(publication),
                    "PDF_FONT_VERIFIER_UNAVAILABLE",
                    "PDF font verification requires pypdf or an equivalent verifier.",
                    relative,
                )
            )
        elif not evidence.get("fonts"):
            detail = str(evidence.get("reason", "no font objects were found"))
            issues.append(
                _issue(
                    _publication_severity(publication),
                    "PDF_FONTS_UNVERIFIED",
                    f"PDF fonts could not be verified: {detail}.",
                    relative,
                )
            )
    return issues


def _requires_colorbar(metadata: dict[str, Any], spec_text: str) -> bool:
    panel_types = {str(value).lower().replace("-", "_") for value in metadata.get("panel_types", []) if value}
    if "heatmap" in panel_types:
        return True
    if re.search(r"(?:continuous_color|color_encoding)\s*:\s*(?:true|continuous)", spec_text, re.IGNORECASE):
        return True
    return any("heatmap" in value.lower() for value in SPEC_PANEL_TYPE_RE.findall(spec_text))


def _colorbar_issues(metadata: dict[str, Any], spec_text: str, svg_text: Iterable[str]) -> list[PublicationIssue]:
    if not _requires_colorbar(metadata, spec_text):
        return []
    labels = [match.group(1).strip(" '\"") for match in SPEC_COLOURBAR_RE.finditer(spec_text)]
    labels = [label for label in labels if label and label.lower() not in {"null", "none", "~"}]
    if not labels:
        return [
            _issue(
                "P1",
                "COLORBAR_LABEL_MISSING",
                "Continuous colour encodings require a labeled colorbar.",
                "sources/figure.yaml",
            )
        ]
    rendered = " ".join(svg_text)
    if not any(label in rendered for label in labels):
        return [
            _issue(
                "P1",
                "COLORBAR_NOT_RENDERED",
                "The FigureSpec requests a colorbar label that was not found in SVG text.",
                "exports",
            )
        ]
    return []


def _cjk_issues(metadata: dict[str, Any], spec_text: str, svg_text: Iterable[str], publication: bool) -> list[PublicationIssue]:
    texts = [spec_text, *svg_text]
    cjk_present = any(CJK_RE.search(text) for text in texts)
    if not cjk_present:
        return []
    issues: list[PublicationIssue] = []
    joined = "\n".join(texts)
    if "\ufffd" in joined or "□" in joined:
        issues.append(
            _issue("P1", "CJK_GLYPH_INVALID", "CJK or symbol text contains a replacement/tofu glyph marker.", "font")
        )
    font = _as_mapping(metadata.get("font"))
    if not font.get("cjk_font"):
        issues.append(
            _issue(
                _publication_severity(publication),
                "CJK_FONT_EVIDENCE_MISSING",
                "CJK content requires backend_metadata.font.cjk_font evidence.",
                "backend_metadata.font",
            )
        )
    if font.get("glyph_warnings"):
        issues.append(
            _issue("P1", "CJK_GLYPH_WARNING", "Renderer reported glyph/font warnings.", "backend_metadata.font.glyph_warnings")
        )
    return issues


def _dedupe(issues: Iterable[PublicationIssue]) -> list[PublicationIssue]:
    seen: set[tuple[str, str, str, str]] = set()
    output: list[PublicationIssue] = []
    for issue in issues:
        key = (issue.severity, issue.code, issue.message, issue.location)
        if key not in seen:
            seen.add(key)
            output.append(issue)
    severity_order = {"P0": 0, "P1": 1, "P2": 2}
    return sorted(output, key=lambda issue: (severity_order.get(issue.severity, 9), issue.code, issue.location, issue.message))


def run_qa(package_dir: Path, manifest: dict[str, Any], publication: bool = False) -> list[PublicationIssue]:
    """Check a figure package without importing any renderer backend.

    P0 is malformed/corrupt state.  P1 blocks publication.  P2 remains an
    actionable warning in a draft package.  Callers decide whether a draft
    should exit non-zero; the public CLI only fails closed for ``--publication``.
    """

    package_dir = Path(package_dir)
    issues: list[PublicationIssue] = []
    if not package_dir.is_dir():
        return [_issue("P0", "PACKAGE_MISSING", "Figure package directory does not exist.", str(package_dir))]
    manifest = _check_manifest_shape(manifest, issues)
    if manifest.get("__qa_yaml_unavailable"):
        issues.append(
            _issue(
                _publication_severity(publication),
                "YAML_CAPABILITY_MISSING",
                "PyYAML was unavailable while loading the manifest; publication status cannot be verified safely.",
                "figure_manifest.yaml",
            )
        )
    editable_sources = _manifest_paths(package_dir, manifest, "editable_sources", issues)
    exports = _manifest_paths(package_dir, manifest, "exports", issues)
    if not editable_sources:
        issues.append(_issue("P1", "EDITABLE_SOURCE_MISSING", "Figure package has no editable source files.", "editable_sources"))
    if not exports:
        issues.append(_issue("P1", "EXPORTS_MISSING", "Figure package has no export files.", "exports"))
    for relative, path in [*editable_sources, *exports]:
        if not path.is_file():
            issues.append(_issue("P1", "PACKAGE_FILE_MISSING", "Manifest references a missing package file.", relative))
    issues.extend(_provenance_issues(package_dir, manifest))
    existing_editable = [(relative, path) for relative, path in editable_sources if path.is_file()]
    if existing_editable and not any(path.suffix.lower() in EDITABLE_SUFFIXES for _, path in existing_editable):
        issues.append(
            _issue("P1", "EDITABLE_SOURCE_UNSUPPORTED", "No editable source has a supported editable extension.", "editable_sources")
        )
    for relative, path in existing_editable:
        if path.suffix.lower() == ".drawio":
            issues.extend(_drawio_issues(path))

    figure = _as_mapping(manifest.get("figure"))
    caption_rel = figure.get("caption")
    caption_text = ""
    if caption_rel:
        caption_path, path_issue = _safe_package_path(package_dir, caption_rel)
        if path_issue:
            issues.append(path_issue)
        elif caption_path is not None and caption_path.is_file():
            caption_text = _read_text(caption_path).strip()
        else:
            issues.append(_issue("P1", "CAPTION_FILE_MISSING", "External caption file is missing.", str(caption_rel)))

    expected_static_files = (
        package_dir / "sources" / "figure.yaml",
        package_dir / "sources" / "provenance.json",
        *(package_dir / relative for relative in REQUIRED_SIDECARS),
    )
    for path in expected_static_files:
        if not path.is_file():
            issue_code = "PACKAGE_SIDECAR_MISSING" if path.name in {"visual-spec.md", "layout-grid.md", "asset-ledger.yaml", "defect-log.md"} else "PACKAGE_PROVENANCE_MISSING"
            issues.append(
                _issue(
                    "P1",
                    issue_code,
                    "Required figure-package source, provenance, or design sidecar is missing.",
                    path.relative_to(package_dir).as_posix(),
                )
            )
    spec_text = _packaged_spec_text(package_dir)
    metadata = _as_mapping(manifest.get("backend_metadata"))
    physical_size = _physical_size(metadata, issues)

    existing_exports = [(relative, path) for relative, path in exports if path.is_file()]
    svg_paths = [(relative, path) for relative, path in existing_exports if path.suffix.lower() == ".svg"]
    pdf_paths = [(relative, path) for relative, path in existing_exports if path.suffix.lower() == ".pdf"]
    png_paths = [(relative, path) for relative, path in existing_exports if path.suffix.lower() == ".png"]
    if not svg_paths:
        issues.append(_issue("P1", "SVG_EXPORT_MISSING", "Publication packages require an SVG export.", "exports"))
    if not pdf_paths:
        issues.append(_issue("P1", "PDF_EXPORT_MISSING", "Publication packages require a PDF export.", "exports"))
    if not png_paths:
        issues.append(_issue("P1", "PNG_EXPORT_MISSING", "Publication packages require PNG exports.", "exports"))
    elif not any("preview" in path.name.lower() for _, path in png_paths):
        issues.append(_issue("P1", "PNG_PREVIEW_MISSING", "A 150 DPI final-size preview PNG is required.", "exports"))
    elif not any("preview" not in path.name.lower() for _, path in png_paths):
        issues.append(_issue("P1", "PNG_PUBLICATION_MISSING", "A 450 DPI publication PNG is required.", "exports"))

    svg_text: list[str] = []
    colours: set[tuple[int, int, int]] = set()
    for relative, path in svg_paths:
        root, svg_issues = _parse_svg(path)
        issues.extend(svg_issues)
        if root is None:
            continue
        current_text = _svg_text_nodes(root)
        svg_text.extend(current_text)
        if not current_text:
            issues.append(_issue("P1", "SVG_TEXT_NOT_EDITABLE", "SVG has no editable text or foreignObject text nodes.", relative))
        issues.extend(_svg_geometry_issues(root, path))
        issues.extend(_svg_flow_geometry_issues(root, path))
        colours.update(_svg_colours(path))
    normalized_caption = re.sub(r"\s+", " ", caption_text).strip()
    normalized_svg_text = " ".join(svg_text)
    if normalized_caption and len(normalized_caption) >= 16 and normalized_caption in normalized_svg_text:
        issues.append(_issue("P1", "CAPTION_EMBEDDED_IN_SVG", "Caption text must remain external to the image canvas.", "caption.md"))
    for text in svg_text:
        if len(text) > LONG_IN_FIGURE_TEXT_CHARS:
            issues.append(
                _issue("P1", "LONG_IN_FIGURE_TEXT", "Long titles or claims belong in caption.md, not inside the figure.", "exports")
            )
            break
    issues.extend(_colorbar_issues(metadata, spec_text, svg_text))
    issues.extend(_cjk_issues(metadata, spec_text, svg_text, publication))
    issues.extend(_colour_accessibility_issues(colours, spec_text, manifest, publication))
    issues.extend(_png_issues(png_paths, metadata, physical_size))
    issues.extend(_pdf_issues(pdf_paths, publication))

    review_status = _visual_review_status(manifest, spec_text)
    if review_status != "approved":
        issues.append(
            _issue(
                _publication_severity(publication),
                "VISUAL_REVIEW_PENDING",
                "Publication requires visual_review.status: approved after inspection of the final-size preview.",
                "visual_review.status",
            )
        )
    issues.extend(_workflow_review_issues(package_dir, manifest, publication))
    return _dedupe(issues)


def svg_object_statistics(path: Path) -> dict[str, Any]:
    """Return stable SVG object statistics for non-hash visual regression."""

    root, issues = _parse_svg(Path(path))
    if root is None:
        raise ValueError(issues[0].message if issues else "SVG could not be parsed")
    counts = Counter(_local_name(node.tag) for node in root.iter())
    text_nodes = _svg_text_nodes(root)
    return {
        "elements": dict(sorted(counts.items())),
        "text_nodes": len(text_nodes),
        "text_characters": sum(len(text) for text in text_nodes),
        "colours": len(_svg_colours(Path(path))),
        "view_box": root.attrib.get("viewBox", ""),
    }


def compare_svg_object_statistics(
    baseline: dict[str, Any], candidate: dict[str, Any], *, tolerances: dict[str, int] | None = None
) -> dict[str, Any]:
    """Compare structural SVG metrics with explicit tolerances, never a hash."""

    tolerances = {"text_nodes": 0, "text_characters": 8, "colours": 1, **(tolerances or {})}
    differences: dict[str, dict[str, Any]] = {}
    for key in ("text_nodes", "text_characters", "colours"):
        expected = int(baseline.get(key, 0))
        actual = int(candidate.get(key, 0))
        if abs(actual - expected) > int(tolerances.get(key, 0)):
            differences[key] = {"baseline": expected, "candidate": actual, "tolerance": tolerances.get(key, 0)}
    baseline_elements = _as_mapping(baseline.get("elements"))
    candidate_elements = _as_mapping(candidate.get("elements"))
    for element in sorted(set(baseline_elements) | set(candidate_elements)):
        expected = int(baseline_elements.get(element, 0))
        actual = int(candidate_elements.get(element, 0))
        tolerance = int(tolerances.get(f"element:{element}", 0))
        if abs(actual - expected) > tolerance:
            differences[f"element:{element}"] = {"baseline": expected, "candidate": actual, "tolerance": tolerance}
    return {"passed": not differences, "differences": differences, "baseline": baseline, "candidate": candidate}


def tolerant_image_comparison(
    baseline: Path,
    candidate: Path,
    *,
    pixel_tolerance: int = 12,
    changed_fraction_tolerance: float = 0.015,
    mean_difference_tolerance: float = 2.5,
) -> dict[str, Any]:
    """Compare rasters by tolerant per-pixel statistics, not whole-image hashes."""

    try:
        from PIL import Image, ImageChops
    except ImportError:
        return {"available": False, "passed": False, "reason": "Pillow is not installed"}
    try:
        with Image.open(baseline) as first, Image.open(candidate) as second:
            if first.size != second.size:
                return {
                    "available": True,
                    "passed": False,
                    "reason": "image dimensions differ",
                    "baseline_size": first.size,
                    "candidate_size": second.size,
                }
            diff = ImageChops.difference(first.convert("RGB"), second.convert("RGB")).convert("L")
            histogram = diff.histogram()
            pixels = first.size[0] * first.size[1]
            changed = sum(histogram[pixel_tolerance + 1 :])
            mean_difference = sum(index * count for index, count in enumerate(histogram)) / max(1, pixels)
            changed_fraction = changed / max(1, pixels)
    except OSError as exc:
        return {"available": True, "passed": False, "reason": str(exc)}
    passed = changed_fraction <= changed_fraction_tolerance and mean_difference <= mean_difference_tolerance
    return {
        "available": True,
        "passed": passed,
        "changed_fraction": changed_fraction,
        "mean_difference": mean_difference,
        "pixel_tolerance": pixel_tolerance,
        "changed_fraction_tolerance": changed_fraction_tolerance,
        "mean_difference_tolerance": mean_difference_tolerance,
    }


def load_manifest(path: Path) -> dict[str, Any]:
    """Load a manifest without applying FigureSpec validation to it."""

    path = Path(path)
    if not path.is_file():
        raise ValueError(f"Manifest not found: {path}")
    text = _read_text(path)
    try:
        import yaml
    except ImportError:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("YAML manifest support requires PyYAML.") from exc
        if isinstance(data, dict):
            # JSON is a YAML subset and is useful for a draft diagnostic on a
            # minimal machine, but publication mode must report the missing
            # parser capability instead of silently treating it as verified.
            data["__qa_yaml_unavailable"] = True
    else:
        try:
            data = yaml.safe_load(text)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Could not parse manifest: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Manifest root must be a mapping.")
    return data


def write_qa_reports(qa_dir: Path, issues: Iterable[PublicationIssue], manifest: dict[str, Any]) -> tuple[Path, Path]:
    """Write stable machine- and human-readable QA reports."""

    qa_dir = Path(qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    normalized = _dedupe(issues)
    counts = {severity: sum(issue.severity == severity for issue in normalized) for severity in ("P0", "P1", "P2")}
    figure = _as_mapping(manifest.get("figure"))
    build = _as_mapping(manifest.get("build"))
    payload = {
        "qa_version": QA_VERSION,
        "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
        "figure_id": figure.get("id", ""),
        "profile": build.get("profile", ""),
        "backend": build.get("backend", ""),
        "summary": {
            "issue_count": len(normalized),
            "publication_blocked": any(issue.severity in {"P0", "P1"} for issue in normalized),
            **counts,
        },
        "issues": [issue.as_dict() for issue in normalized],
    }
    json_path = qa_dir / "qa.json"
    markdown_path = qa_dir / "qa.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Figure Package QA",
        "",
        f"Figure: `{payload['figure_id'] or 'unknown'}`",
        f"Profile: `{payload['profile'] or 'unknown'}`",
        f"Backend: `{payload['backend'] or 'unknown'}`",
        "",
        f"P0: {counts['P0']}  P1: {counts['P1']}  P2: {counts['P2']}",
        "",
        "| Severity | Code | Location | Detail |",
        "| --- | --- | --- | --- |",
    ]
    if normalized:
        for issue in normalized:
            detail = issue.message.replace("|", "\\|").replace("\n", " ")
            location = issue.location.replace("|", "\\|") or "-"
            lines.append(f"| {issue.severity} | `{issue.code}` | `{location}` | {detail} |")
    else:
        lines.append("| - | - | - | No issues found. |")
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, markdown_path
