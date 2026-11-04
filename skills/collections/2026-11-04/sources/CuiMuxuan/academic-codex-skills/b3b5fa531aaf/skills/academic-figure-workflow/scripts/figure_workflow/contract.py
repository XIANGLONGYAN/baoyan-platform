"""Stable contracts shared by the figure-package CLI and backends."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from typing import Any


SCHEMA_VERSION = "2"
MANIFEST_SCHEMA_VERSION = "2"
SUPPORTED_MANIFEST_SCHEMA_VERSIONS = {"1", MANIFEST_SCHEMA_VERSION}
PROFILE_NAMES = {"screen_preview", "journal_single", "journal_double", "thesis_zh"}
FIGURE_KINDS = {"quantitative", "workflow", "architecture", "mechanism"}
BACKENDS = {"auto", "matplotlib", "drawio", "svg"}
FAIL_SEVERITIES = {"P0", "P1"}
DIAGRAM_TOPOLOGIES = {"linear", "branch_join", "swimlane", "feedback_loop", "hub_spoke", "dag"}
DIAGRAM_LAYOUT_MODES = {"auto", "manual"}
DIAGRAM_LAYOUT_ENGINES = {"auto", "builtin", "graphviz"}
DIAGRAM_EDGE_KINDS = {
    "success", "failure", "optional", "feedback", "data", "control", "evidence", "annotation",
    # Architecture semantics: these are rendered with explicit non-colour
    # cues and routed outside the primary stage graph when appropriate.
    "skip", "residual", "attention", "tensor",
}
DIAGRAM_PORTS = {"top", "right", "bottom", "left"}
DIAGRAM_SHAPES = {"process", "data", "document", "decision", "note", "container"}
VISUAL_REVIEW_STATUSES = {"pending", "approved", "rejected"}
UNSAFE_FILE_ID_RE = re.compile(r"[\\/:*?\"<>|\x00-\x1f]")


class FigureSpecError(ValueError):
    """Raised when a FigureSpec cannot be loaded or validated."""


class OptionalCapabilityError(RuntimeError):
    """Raised when a requested optional renderer or parser is unavailable."""


@dataclass(frozen=True)
class PublicationIssue:
    severity: str
    code: str
    message: str
    location: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "location": self.location,
        }


@dataclass
class BuildResult:
    backend: str
    editable_sources: list[Path] = field(default_factory=list)
    exports: list[Path] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    issues: list[PublicationIssue] = field(default_factory=list)


@dataclass
class BuildContext:
    spec: dict[str, Any]
    spec_path: Path
    output_dir: Path
    profile: str
    backend: str
    publication: bool

    @property
    def source_dir(self) -> Path:
        return self.output_dir / "sources"

    @property
    def export_dir(self) -> Path:
        return self.output_dir / "exports"

    @property
    def qa_dir(self) -> Path:
        return self.output_dir / "qa"

    @property
    def figure(self) -> dict[str, Any]:
        return self.spec["figure"]


def _yaml_module():
    try:
        import yaml
    except ImportError as exc:
        raise OptionalCapabilityError(
            "YAML FigureSpec support requires PyYAML; install requirements-figure-optional.txt."
        ) from exc
    return yaml


def load_spec(path: Path) -> dict[str, Any]:
    if path.suffix.lower() not in {".yaml", ".yml"}:
        raise FigureSpecError("FigureSpec must be YAML; CSV and JSON panel specifications are unsupported.")
    if not path.is_file():
        raise FigureSpecError(f"FigureSpec not found: {path}")
    try:
        data = _yaml_module().safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise FigureSpecError(f"Could not parse FigureSpec: {exc}") from exc
    if not isinstance(data, dict):
        raise FigureSpecError("FigureSpec root must be a mapping.")
    validate_spec(data)
    return data


def load_manifest(path: Path) -> dict[str, Any]:
    """Read a build manifest without treating it as a new FigureSpec."""

    if path.suffix.lower() not in {".yaml", ".yml"}:
        raise FigureSpecError("Manifest must be YAML.")
    if not path.is_file():
        raise FigureSpecError(f"Manifest not found: {path}")
    try:
        data = _yaml_module().safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise FigureSpecError(f"Could not parse manifest: {exc}") from exc
    if not isinstance(data, dict):
        raise FigureSpecError("Manifest root must be a mapping.")
    if str(data.get("manifest_schema_version", "1")) not in SUPPORTED_MANIFEST_SCHEMA_VERSIONS:
        raise FigureSpecError(
            f"manifest_schema_version must be one of {sorted(SUPPORTED_MANIFEST_SCHEMA_VERSIONS)!r}."
        )
    figure = data.get("figure")
    build = data.get("build")
    if not isinstance(figure, dict) or not figure.get("id") or not figure.get("kind"):
        raise FigureSpecError("Manifest requires figure.id and figure.kind.")
    if not isinstance(build, dict) or not build.get("backend") or not build.get("profile"):
        raise FigureSpecError("Manifest requires build.backend and build.profile.")
    for field in ("editable_sources", "exports"):
        if not isinstance(data.get(field, []), list):
            raise FigureSpecError(f"Manifest field {field} must be a list.")
    return data


def dump_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_yaml_module().safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def validate_spec(spec: dict[str, Any]) -> None:
    if str(spec.get("schema_version")) != SCHEMA_VERSION:
        raise FigureSpecError(f"schema_version must be {SCHEMA_VERSION!r}.")
    figure = spec.get("figure")
    if not isinstance(figure, dict):
        raise FigureSpecError("FigureSpec requires a figure mapping.")
    for required in ("id", "kind", "claim_anchor_id", "caption"):
        if not figure.get(required):
            raise FigureSpecError(f"figure.{required} is required.")
    figure_id = str(figure["id"]).strip()
    if not figure_id or figure_id in {".", ".."} or figure_id.endswith((".", " ")) or UNSAFE_FILE_ID_RE.search(figure_id):
        raise FigureSpecError("figure.id must be a safe file stem without path separators or reserved characters.")
    if figure["kind"] not in FIGURE_KINDS:
        raise FigureSpecError(f"Unsupported figure.kind: {figure['kind']}")
    profile = spec.get("profile", "journal_double")
    if profile not in PROFILE_NAMES:
        raise FigureSpecError(f"Unsupported profile: {profile}")
    backend = spec.get("backend", "auto")
    if backend in {"office", "powerpoint", "wps"}:
        raise FigureSpecError(
            "Office/PPT/WPS live control is not a renderer in schema v2; use Draw.io or SVG editable output and inspect the office_adapter capability diagnostic."
        )
    if backend not in BACKENDS:
        raise FigureSpecError(f"Unsupported backend: {backend}")
    if not isinstance(spec.get("sources", []), list):
        raise FigureSpecError("sources must be a list when supplied.")
    for field in ("layout", "visual_review"):
        if field in spec and not isinstance(spec[field], dict):
            raise FigureSpecError(f"{field} must be a mapping when supplied.")
    if "panels" in spec and not isinstance(spec["panels"], list):
        raise FigureSpecError("panels must be a list when supplied.")

    if figure["kind"] not in {"workflow", "architecture"}:
        return

    diagram = spec.get("diagram")
    if not isinstance(diagram, dict):
        raise FigureSpecError("workflow and architecture FigureSpecs require a diagram mapping.")
    layout = diagram.get("layout")
    if not isinstance(layout, dict):
        raise FigureSpecError("diagram.layout must be a mapping for workflow and architecture figures.")
    topology = str(layout.get("topology") or "").strip().lower()
    if topology not in DIAGRAM_TOPOLOGIES:
        raise FigureSpecError(f"diagram.layout.topology must be one of {sorted(DIAGRAM_TOPOLOGIES)!r}.")
    mode = str(layout.get("mode") or "auto").strip().lower()
    if mode not in DIAGRAM_LAYOUT_MODES:
        raise FigureSpecError(f"diagram.layout.mode must be one of {sorted(DIAGRAM_LAYOUT_MODES)!r}.")
    engine = str(layout.get("engine") or "auto").strip().lower()
    if engine not in DIAGRAM_LAYOUT_ENGINES:
        raise FigureSpecError(f"diagram.layout.engine must be one of {sorted(DIAGRAM_LAYOUT_ENGINES)!r}.")
    if "columns" in layout:
        raise FigureSpecError("diagram.layout.columns was removed in schema v2; select a topology instead.")
    if "channel_gap_mm" in layout:
        try:
            if float(layout["channel_gap_mm"]) <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise FigureSpecError("diagram.layout.channel_gap_mm must be a positive number.") from exc
    if "grid_mm" in layout:
        try:
            if float(layout["grid_mm"]) <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise FigureSpecError("diagram.layout.grid_mm must be a positive number.") from exc
    nodes = diagram.get("nodes")
    edges = diagram.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise FigureSpecError("diagram.nodes and diagram.edges must be lists.")
    if figure["kind"] == "architecture":
        architecture = diagram.get("architecture", {})
        if architecture is not None and not isinstance(architecture, dict):
            raise FigureSpecError("diagram.architecture must be a mapping when supplied.")
        if isinstance(architecture, dict):
            for field in ("stages", "views", "legend"):
                if field in architecture and not isinstance(architecture[field], (list, dict)):
                    raise FigureSpecError(f"diagram.architecture.{field} must be a list or mapping.")
    positioned = [node for node in nodes if isinstance(node, dict) and ("x" in node or "y" in node)]
    if mode == "manual" and len(positioned) != len(nodes):
        raise FigureSpecError("diagram.layout.mode=manual requires x and y for every node.")
    if mode == "auto" and positioned:
        raise FigureSpecError("Node coordinates require diagram.layout.mode=manual in schema v2.")
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            raise FigureSpecError(f"diagram.edges[{index}] must be a mapping.")
        kind = str(edge.get("kind") or "success").strip().lower()
        if kind not in DIAGRAM_EDGE_KINDS:
            raise FigureSpecError(f"diagram.edges[{index}].kind must be one of {sorted(DIAGRAM_EDGE_KINDS)!r}.")
        for field in ("source_port", "target_port"):
            value = edge.get(field)
            if value is not None and str(value).strip().lower() not in DIAGRAM_PORTS:
                raise FigureSpecError(f"diagram.edges[{index}].{field} must be one of {sorted(DIAGRAM_PORTS)!r}.")
        route = str(edge.get("route") or "auto").strip().lower()
        if route not in {"auto", "manual", "feedback", "skip"}:
            raise FigureSpecError(f"diagram.edges[{index}].route must be auto, manual, feedback, or skip.")
        if route == "manual" and not isinstance(edge.get("waypoints"), list):
            raise FigureSpecError(f"diagram.edges[{index}].waypoints must be a list for manual routing.")
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise FigureSpecError(f"diagram.nodes[{index}] must be a mapping.")
        shape = str(node.get("shape") or "process").strip().lower()
        if shape not in DIAGRAM_SHAPES:
            raise FigureSpecError(f"diagram.nodes[{index}].shape must be one of {sorted(DIAGRAM_SHAPES)!r}.")
        if figure["kind"] == "architecture":
            for field in ("stage", "stage_id", "module", "operator", "tensor", "tensor_shape"):
                if field in node and not isinstance(node[field], (str, int, float)):
                    raise FigureSpecError(f"diagram.nodes[{index}].{field} must be a scalar display value.")
            for field in ("repeat", "repeats", "depth"):
                if field in node:
                    try:
                        if int(node[field]) < 1:
                            raise ValueError
                    except (TypeError, ValueError) as exc:
                        raise FigureSpecError(f"diagram.nodes[{index}].{field} must be a positive integer.") from exc
    review = spec.get("visual_review")
    if not isinstance(review, dict):
        raise FigureSpecError("workflow and architecture FigureSpecs require visual_review metadata.")
    status = str(review.get("status") or "pending").strip().lower()
    if status not in VISUAL_REVIEW_STATUSES:
        raise FigureSpecError(f"visual_review.status must be one of {sorted(VISUAL_REVIEW_STATUSES)!r}.")
    if status == "approved":
        for field in ("reviewer", "passes", "evidence", "checks", "remaining_defects"):
            if field not in review:
                raise FigureSpecError(f"visual_review.{field} is required when status is approved.")
        if not isinstance(review["passes"], int) or review["passes"] < 1 or review["passes"] > 3:
            raise FigureSpecError("visual_review.passes must be an integer between 1 and 3.")
        if not isinstance(review["checks"], list) or not isinstance(review["remaining_defects"], list):
            raise FigureSpecError("visual_review.checks and visual_review.remaining_defects must be lists.")


def resolve_backend(spec: dict[str, Any], requested: str | None = None) -> str:
    backend = requested or spec.get("backend", "auto")
    if backend != "auto":
        return backend
    return {
        "quantitative": "matplotlib",
        "workflow": "drawio",
        "architecture": "drawio",
        "mechanism": "svg",
    }[spec["figure"]["kind"]]


def prepare_package(context: BuildContext) -> dict[str, Any]:
    for directory in (context.source_dir, context.export_dir, context.qa_dir):
        directory.mkdir(parents=True, exist_ok=True)

    spec_copy = context.source_dir / "figure.yaml"
    if context.spec_path.resolve() != spec_copy.resolve():
        shutil.copy2(context.spec_path, spec_copy)
    caption_path = context.output_dir / "caption.md"
    caption_path.write_text(str(context.figure["caption"]).strip() + "\n", encoding="utf-8")

    sources: list[dict[str, str]] = []
    packaged_paths: dict[str, str] = {}
    basename_paths: dict[str, str | None] = {}
    spec_directory = context.spec_path.parent.resolve()
    for source in context.spec.get("sources", []):
        if not isinstance(source, dict) or not source.get("path"):
            raise FigureSpecError("Each source must be a mapping with a path.")
        origin = (context.spec_path.parent / str(source["path"])).resolve()
        if not origin.is_file():
            raise FigureSpecError(f"Source file not found: {origin}")
        try:
            # Keep a rebuild stable: a previously packaged ``data/foo.csv``
            # should remain ``data/foo.csv`` rather than nesting on every
            # rebuild.
            relative_origin = origin.relative_to(spec_directory / "data")
        except ValueError:
            try:
                relative_origin = origin.relative_to(spec_directory)
            except ValueError:
                # Preserve reproducibility without embedding an arbitrary
                # absolute path into the package layout.
                relative_origin = Path(origin.name)
        destination = context.source_dir / "data" / relative_origin
        destination.parent.mkdir(parents=True, exist_ok=True)
        if origin != destination.resolve():
            shutil.copy2(origin, destination)
        packaged_path = destination.relative_to(context.source_dir).as_posix()
        source_path = str(source["path"]).replace("\\", "/")
        packaged_paths[source_path] = packaged_path
        basename = Path(source_path).name
        if basename not in basename_paths:
            basename_paths[basename] = packaged_path
        elif basename_paths[basename] != packaged_path:
            basename_paths[basename] = None
        sources.append(
            {
                "role": str(source.get("role", "data")),
                "source": str(origin),
                "packaged_path": destination.relative_to(context.output_dir).as_posix(),
                "sha256": sha256(origin.read_bytes()).hexdigest(),
            }
        )

    if context.backend == "matplotlib":
        # A rebuild spec points panel data at the copied sources.  Keep the
        # original FigureSpec unchanged as the audit artifact, then give the
        # editable Python source a portable, package-local input file.
        rebuild_spec = deepcopy(context.spec)
        for source in rebuild_spec.get("sources", []):
            if isinstance(source, dict) and source.get("path"):
                original = str(source["path"]).replace("\\", "/")
                source["path"] = packaged_paths.get(original, original)
        for panel in rebuild_spec.get("panels", []):
            if not isinstance(panel, dict) or not isinstance(panel.get("data"), str):
                continue
            original = str(panel["data"]).replace("\\", "/")
            replacement = packaged_paths.get(original)
            if replacement is None:
                replacement = basename_paths.get(Path(original).name)
            if replacement:
                panel["data"] = replacement
        dump_yaml(context.source_dir / "rebuild.yaml", rebuild_spec)

        # Copy only this local runtime so the generated quantitative rebuild
        # entry point remains executable after the package leaves this checkout.
        runtime_source = Path(__file__).resolve().parent
        runtime_destination = context.source_dir / "figure_workflow"
        if runtime_source != runtime_destination.resolve():
            shutil.copytree(
                runtime_source,
                runtime_destination,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
    provenance = {
        "figure_id": context.figure["id"],
        "claim_anchor_id": context.figure["claim_anchor_id"],
        "spec_sha256": sha256(context.spec_path.read_bytes()).hexdigest(),
        "sources": sources,
    }
    (context.source_dir / "provenance.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return provenance


def manifest_payload(context: BuildContext, result: BuildResult, provenance: dict[str, Any]) -> dict[str, Any]:
    def relative(path: Path) -> str:
        return path.resolve().relative_to(context.output_dir.resolve()).as_posix()

    return {
        "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
        "schema_version": SCHEMA_VERSION,
        "figure": {
            "id": context.figure["id"],
            "kind": context.figure["kind"],
            "claim_anchor_id": context.figure["claim_anchor_id"],
            "caption": "caption.md",
        },
        "build": {
            "profile": context.profile,
            "backend": result.backend,
            "publication_requested": context.publication,
        },
        "visual_review": context.spec.get("visual_review", {"status": "pending"}),
        "spec_path": "sources/figure.yaml",
        "editable_sources": [relative(path) for path in result.editable_sources],
        "exports": [relative(path) for path in result.exports],
        "provenance": provenance,
        "backend_metadata": result.metadata,
    }


def has_blocking_issues(issues: list[PublicationIssue]) -> bool:
    return any(issue.severity in FAIL_SEVERITIES for issue in issues)
