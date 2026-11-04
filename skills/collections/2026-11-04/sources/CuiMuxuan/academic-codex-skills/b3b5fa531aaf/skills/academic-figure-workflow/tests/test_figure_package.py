from __future__ import annotations

import json
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib
import xml.etree.ElementTree as ET

import pytest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from figure_workflow.contract import BuildContext, has_blocking_issues, load_spec
from figure_workflow.diagram_common import _append_text, build_diagram_model
from figure_workflow.diagram_layout import LayoutEdge, LayoutNode, LayoutOptions, layout_diagram
from figure_workflow.text_markup import to_drawio_html, to_matplotlib_text, to_unicode_scripts
from figure_workflow.qa import (
    compare_svg_object_statistics,
    load_manifest,
    read_png_metadata,
    run_qa,
    svg_object_statistics,
    write_qa_reports,
)


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def _write_png(path: Path, width: int, height: int, dpi: int) -> None:
    ppm = round(dpi / 0.0254)
    raw_row = b"\x00" + bytes([255, 255, 255, 255]) * width
    payload = b"".join(raw_row for _ in range(height))
    data = b"\x89PNG\r\n\x1a\n"
    data += _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    data += _chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
    data += _chunk(b"IDAT", zlib.compress(payload))
    data += _chunk(b"IEND", b"")
    path.write_bytes(data)


def _make_package(tmp_path: Path, *, visual_review: str = "pending") -> tuple[Path, dict]:
    package = tmp_path / "package"
    (package / "sources").mkdir(parents=True)
    (package / "exports").mkdir()
    (package / "qa").mkdir()
    (package / "sources" / "figure.yaml").write_text(
        """schema_version: \"2\"
profile: journal_single
backend: svg
figure:
  id: qa_fixture
  kind: quantitative
  claim_anchor_id: C1
  caption: \"External caption\"
panels:
  - type: heatmap
visual_review:
  status: %s
""" % visual_review,
        encoding="utf-8",
    )
    (package / "sources" / "provenance.json").write_text("{}\n", encoding="utf-8")
    (package / "sources" / "editable.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect x="5" y="5" width="20" height="20" fill="#e41a1c"/>'
        '<rect x="35" y="5" width="20" height="20" fill="#00a651"/>'
        '<text x="10" y="70">A label</text></svg>',
        encoding="utf-8",
    )
    (package / "exports" / "qa_fixture.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect x="5" y="5" width="20" height="20" fill="#e41a1c"/>'
        '<rect x="35" y="5" width="20" height="20" fill="#00a651"/>'
        '<text x="10" y="70">A label</text></svg>',
        encoding="utf-8",
    )
    (package / "exports" / "qa_fixture.png").parent.mkdir(exist_ok=True)
    _write_png(package / "exports" / "qa_fixture.png", 450, 450, 450)
    _write_png(package / "exports" / "qa_fixture_preview.png", 150, 150, 150)
    (package / "exports" / "qa_fixture.pdf").write_bytes(b"%PDF-1.4\n% invalid fixture\n")
    (package / "caption.md").write_text("External caption\n", encoding="utf-8")
    manifest = {
        "manifest_schema_version": "2",
        "schema_version": "2",
        "figure": {"id": "qa_fixture", "kind": "quantitative", "claim_anchor_id": "C1", "caption": "caption.md"},
        "build": {"profile": "journal_single", "backend": "svg", "publication_requested": False},
        "editable_sources": ["sources/editable.svg"],
        "exports": [
            "exports/qa_fixture.svg",
            "exports/qa_fixture.pdf",
            "exports/qa_fixture.png",
            "exports/qa_fixture_preview.png",
        ],
        "backend_metadata": {
            "physical_size_mm": {"width": 25.4, "height": 25.4},
            "dpi": {"png": 450, "preview": 150},
            "panel_types": ["heatmap"],
        },
    }
    (package / "figure_manifest.yaml").write_text(json.dumps(manifest), encoding="utf-8")
    return package, manifest


def test_png_metadata_is_read_without_pillow(tmp_path: Path) -> None:
    path = tmp_path / "sample.png"
    _write_png(path, 450, 300, 450)
    metadata = read_png_metadata(path)
    assert metadata["width_px"] == 450
    assert metadata["height_px"] == 300
    assert metadata["dpi_x"] == pytest.approx(450, abs=0.2)
    assert metadata["dpi_y"] == pytest.approx(450, abs=0.2)


def test_svg_object_stats_are_tolerant_and_not_hash_based(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.svg"
    candidate = tmp_path / "candidate.svg"
    baseline.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="5" height="5" fill="#123456"/><text x="1" y="8">A</text></svg>',
        encoding="utf-8",
    )
    candidate.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="5" height="5" fill="#654321"/><text x="1" y="8">AB</text></svg>',
        encoding="utf-8",
    )
    first = svg_object_statistics(baseline)
    second = svg_object_statistics(candidate)
    result = compare_svg_object_statistics(first, second, tolerances={"text_characters": 1, "colours": 1})
    assert result["passed"]
    assert first["elements"]["rect"] == second["elements"]["rect"] == 1


def test_qa_publication_fails_closed_and_draft_only_warns(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path)
    publication_issues = run_qa(package, manifest, publication=True)
    publication_codes = {issue.code for issue in publication_issues}
    assert "VISUAL_REVIEW_PENDING" in publication_codes
    assert "COLORBAR_LABEL_MISSING" in publication_codes
    assert "RED_GREEN_ONLY_SEMANTICS" in publication_codes
    assert "PDF_FONTS_UNVERIFIED" in publication_codes
    assert has_blocking_issues(publication_issues)

    draft_issues = run_qa(package, manifest, publication=False)
    draft_by_code = {issue.code: issue for issue in draft_issues}
    assert draft_by_code["VISUAL_REVIEW_PENDING"].severity == "P2"
    assert draft_by_code["RED_GREEN_ONLY_SEMANTICS"].severity == "P2"
    assert has_blocking_issues(draft_issues)  # the report is actionable; CLI draft mode still exits zero.


def test_qa_rejects_manifest_path_escape_and_writes_reports(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    manifest["editable_sources"] = ["../outside.svg"]
    issues = run_qa(package, manifest, publication=False)
    assert any(issue.code == "MANIFEST_PATH_ESCAPE" and issue.severity == "P0" for issue in issues)
    json_path, markdown_path = write_qa_reports(package / "qa", issues, manifest)
    assert json_path.is_file() and markdown_path.is_file()
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["qa_version"] == "2"
    assert payload["summary"]["issue_count"] == len(issues)


def test_manifest_loader_does_not_apply_figure_spec_validator(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path)
    path = package / "figure_manifest.yaml"
    loaded = load_manifest(path)
    assert loaded["figure"]["caption"] == "caption.md"
    assert loaded["build"]["backend"] == manifest["build"]["backend"]


def test_qa_runs_drawio_static_checks(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    drawio_path = package / "sources" / "invalid.drawio"
    drawio_path.write_text(
        """<mxfile><diagram><mxGraphModel pageWidth=\"100\" pageHeight=\"100\"><root>
<mxCell id=\"0\"/><mxCell id=\"1\" parent=\"0\"/>
<mxCell id=\"node\" value=\"Node\" vertex=\"1\" parent=\"1\"><mxGeometry x=\"5\" y=\"5\" width=\"20\" height=\"20\" as=\"geometry\"/></mxCell>
<mxCell id=\"edge\" edge=\"1\" source=\"node\" target=\"missing\" parent=\"1\"><mxGeometry relative=\"1\" as=\"geometry\"/></mxCell>
</root></mxGraphModel></diagram></mxfile>""",
        encoding="utf-8",
    )
    manifest["editable_sources"] = ["sources/invalid.drawio"]
    manifest["build"]["backend"] = "drawio"
    (package / "figure_manifest.yaml").write_text(json.dumps(manifest), encoding="utf-8")

    issues = run_qa(package, manifest, publication=False)

    assert any(issue.code == "DRAWIO_EDGE_TARGET_MISSING" for issue in issues)


def test_repository_checker_keeps_draft_nonblocking(tmp_path: Path) -> None:
    package, _ = _make_package(tmp_path, visual_review="pending")
    checker = REPOSITORY_ROOT / "scripts" / "figure_package_check.py"

    draft = subprocess.run(
        [sys.executable, str(checker), "--package", str(package), "--draft"],
        capture_output=True,
        text=True,
        check=False,
    )
    publication = subprocess.run(
        [sys.executable, str(checker), "--package", str(package)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert draft.returncode == 0, draft.stdout + draft.stderr
    assert publication.returncode == 1, publication.stdout + publication.stderr


def test_quantitative_package_rebuild_entry_runs_from_its_own_sources(tmp_path: Path) -> None:
    pytest.importorskip("yaml")
    pytest.importorskip("matplotlib")
    fixture = REPOSITORY_ROOT / "tests" / "figure_workflow" / "fixtures" / "quantitative" / "grouped_bar.yaml"
    package = tmp_path / "original-package"
    rebuilt = tmp_path / "rebuilt-package"
    cli = REPOSITORY_ROOT / "scripts" / "figure_package.py"

    build = subprocess.run(
        [sys.executable, str(cli), "build", "--spec", str(fixture), "--output", str(package)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    entry = package / "sources" / "grouped_bar_error.py"
    rebuild = subprocess.run(
        [sys.executable, str(entry), "--output", str(rebuilt)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )

    assert build.returncode == 0, build.stdout + build.stderr
    assert entry.is_file()
    assert (package / "sources" / "rebuild.yaml").is_file()
    assert (package / "sources" / "figure_workflow" / "cli.py").is_file()
    assert rebuild.returncode == 0, rebuild.stdout + rebuild.stderr
    assert (rebuilt / "exports" / "grouped_bar_error.svg").is_file()


@pytest.mark.parametrize(
    "fixture_name",
    [
        "workflow.yaml",
        "workflow-branch-join.yaml",
        "workflow-swimlane.yaml",
        "workflow-feedback-loop.yaml",
        "architecture-hub-spoke.yaml",
        "architecture-sequential-residual.yaml",
        "workflow-bilingual.yaml",
        "workflow-evidence-boundary.yaml",
    ],
)
def test_flow_golden_fixtures_build_with_shared_routes(tmp_path: Path, fixture_name: str) -> None:
    pytest.importorskip("yaml")
    pytest.importorskip("matplotlib")
    fixture = REPOSITORY_ROOT / "tests" / "figure_workflow" / "fixtures" / "diagram" / fixture_name
    package = tmp_path / Path(fixture_name).stem
    cli = REPOSITORY_ROOT / "scripts" / "figure_package.py"

    result = subprocess.run(
        [sys.executable, str(cli), "build", "--spec", str(fixture), "--output", str(package), "--profile", "journal_double", "--publication"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (package / "sources" / "layout-grid.md").is_file()
    drawio = next((package / "sources").glob("*.drawio"))
    svg = next((package / "exports").glob("*.svg"))
    root = ET.parse(drawio).getroot()
    edge_cells = [cell for cell in root.iter() if cell.tag.rsplit("}", 1)[-1] == "mxCell" and cell.attrib.get("edge") == "1"]
    assert edge_cells
    assert all(any(child.tag.rsplit("}", 1)[-1] == "Array" and child.attrib.get("as") == "points" for geometry in cell if geometry.tag.rsplit("}", 1)[-1] == "mxGeometry" for child in geometry) for cell in edge_cells)
    assert all("edgeStyle=orthogonalEdgeStyle" in cell.attrib.get("style", "") for cell in edge_cells)
    manifest = load_manifest(package / "figure_manifest.yaml")
    qa_issues = run_qa(package, manifest, publication=True)
    blocking = [issue for issue in qa_issues if issue.severity in {"P0", "P1"}]
    assert not blocking, "publication QA defects: " + "; ".join(
        f"{issue.code}: {issue.message}" for issue in blocking
    )
    assert svg.is_file()
    assert any(path.name.endswith("-preview.png") for path in (package / "exports").glob("*.png"))
    assert any(path.suffix == ".pdf" for path in (package / "exports").iterdir())


def test_ml_architecture_golden_preserves_semantics(tmp_path: Path) -> None:
    pytest.importorskip("yaml")
    pytest.importorskip("matplotlib")
    fixture = REPOSITORY_ROOT / "tests" / "figure_workflow" / "fixtures" / "diagram" / "architecture-sequential-residual.yaml"
    package = tmp_path / "ml-architecture"
    cli = REPOSITORY_ROOT / "scripts" / "figure_package.py"
    result = subprocess.run(
        [sys.executable, str(cli), "build", "--spec", str(fixture), "--output", str(package), "--profile", "journal_double", "--publication"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    manifest = load_manifest(package / "figure_manifest.yaml")
    architecture = manifest["backend_metadata"]["diagram"]["architecture"]
    assert architecture == {
        "stage_count": 5,
        "tensor_annotation_count": 5,
        "repeated_block_count": 1,
        "shortcut_edge_count": 1,
    }
    drawio = ET.parse(next((package / "sources").glob("*.drawio"))).getroot()
    residual = next(cell for cell in drawio.iter() if cell.attrib.get("data-kind") == "residual")
    assert "dashed=1" in residual.attrib["style"]
    assert residual.attrib.get("data-feedback") == "1"
    assert any(child.tag.rsplit("}", 1)[-1] == "Array" and child.attrib.get("as") == "points" for geometry in residual if geometry.tag.rsplit("}", 1)[-1] == "mxGeometry" for child in geometry)
    encoder = next(cell for cell in drawio.iter() if cell.attrib.get("data-node-id") == "encoder")
    # The final-size inner-box policy may wrap a title without changing its
    # semantic content. Verify the editable hierarchy, not a brittle line
    # break chosen for one physical width.
    encoder_value = encoder.attrib["value"]
    assert encoder_value.startswith("<b>Encoder")
    assert "stack</b>" in encoder_value
    normalized_encoder_value = re.sub(r"<br\s*/?>", " " , encoder_value, flags=re.IGNORECASE)
    normalized_encoder_value = re.sub(r"<[^>]+>", "", normalized_encoder_value)
    normalized_encoder_value = " ".join(normalized_encoder_value.split())
    assert "B x 128 x 64 x 64" in normalized_encoder_value
    assert "×3" in encoder.attrib["value"]


def test_ml_architecture_semantic_gates_fail_closed(tmp_path: Path) -> None:
    pytest.importorskip("yaml")
    fixture = REPOSITORY_ROOT / "tests" / "figure_workflow" / "fixtures" / "diagram" / "architecture-sequential-residual.yaml"
    spec = load_spec(fixture)
    spec["diagram"]["nodes"][0].pop("stage")
    spec["diagram"]["nodes"][0].pop("tensor_shape")
    for node in spec["diagram"]["nodes"]:
        node.pop("emphasis", None)
    context = BuildContext(spec, fixture, tmp_path / "negative-architecture", "journal_double", "drawio", True)
    model = build_diagram_model(context)
    codes = {issue.code for issue in model.issues if issue.severity in {"P0", "P1"}}
    assert "ARCHITECTURE_NODE_STAGE_MISSING" in codes
    assert "ARCHITECTURE_TENSOR_SHAPE_MISSING" in codes
    assert "ARCHITECTURE_CONTRIBUTION_NOT_EMPHASIZED" in codes


def test_flow_svg_crossing_is_a_publication_blocker(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    manifest["figure"]["kind"] = "workflow"
    crossing = package / "exports" / "qa_fixture.svg"
    crossing.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" data-topology="linear">'
        '<rect data-node-id="a" x="5" y="5" width="10" height="10"/><rect data-node-id="b" x="85" y="85" width="10" height="10"/>'
        '<rect data-node-id="c" x="85" y="5" width="10" height="10"/><rect data-node-id="d" x="5" y="85" width="10" height="10"/>'
        '<path data-edge-id="e1" data-edge-source="a" data-edge-target="b" data-edge-kind="success" d="M 15 15 L 85 85"/>'
        '<path data-edge-id="e2" data-edge-source="c" data-edge-target="d" data-edge-kind="success" d="M 85 15 L 15 85"/></svg>',
        encoding="utf-8",
    )
    issues = run_qa(package, manifest, publication=True)
    assert any(issue.code == "SVG_EDGE_EDGE_CROSSING" and issue.severity == "P1" for issue in issues)


def test_flow_svg_parallel_route_crowding_is_a_publication_blocker(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    manifest["figure"]["kind"] = "workflow"
    crowded = package / "exports" / "qa_fixture.svg"
    crowded.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" data-topology="hub_spoke">'
        '<rect data-node-id="a" x="5" y="5" width="5" height="5"/><rect data-node-id="b" x="85" y="5" width="5" height="5"/>'
        '<rect data-node-id="c" x="5" y="35" width="5" height="5"/><rect data-node-id="d" x="85" y="35" width="5" height="5"/>'
        '<path data-edge-id="e1" data-edge-source="a" data-edge-target="b" data-edge-kind="success" d="M 10 20 L 80 20"/>'
        '<path data-edge-id="e2" data-edge-source="c" data-edge-target="d" data-edge-kind="success" d="M 10 21 L 80 21"/></svg>',
        encoding="utf-8",
    )
    issues = run_qa(package, manifest, publication=True)
    assert any(issue.code == "SVG_PARALLEL_ROUTE_CROWDING" and issue.severity == "P1" for issue in issues)


def test_flow_svg_shared_endpoint_route_overlap_is_a_publication_blocker(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    manifest["figure"]["kind"] = "workflow"
    overlap = package / "exports" / "qa_fixture.svg"
    overlap.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" data-topology="branch_join">'
        '<rect data-node-id="source" x="5" y="45" width="10" height="10"/>'
        '<rect data-node-id="a" x="85" y="15" width="10" height="10"/>'
        '<rect data-node-id="b" x="85" y="75" width="10" height="10"/>'
        '<path data-edge-id="e1" data-edge-source="source" data-edge-target="a" data-edge-kind="success" d="M 15 50 L 45 50 L 45 20 L 85 20"/>'
        '<path data-edge-id="e2" data-edge-source="source" data-edge-target="b" data-edge-kind="success" d="M 15 50 L 45 50 L 45 80 L 85 80"/></svg>',
        encoding="utf-8",
    )
    issues = run_qa(package, manifest, publication=True)
    assert any(issue.code == "SVG_ROUTE_SEGMENT_OVERLAP" and issue.severity == "P1" for issue in issues)


def test_approved_workflow_requires_auditable_review_metadata(tmp_path: Path) -> None:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    manifest["figure"]["kind"] = "workflow"
    manifest["visual_review"] = {"status": "approved"}
    issues = run_qa(package, manifest, publication=True)
    codes = {issue.code for issue in issues}
    assert {"FLOW_REVIEWER_MISSING", "FLOW_REVIEW_PASSES_INVALID", "FLOW_REVIEW_CHECKS_MISSING", "FLOW_REVIEW_EVIDENCE_MISSING"}.issubset(codes)


@pytest.fixture(params=["workflow", "architecture"])
def approved_diagram_package(tmp_path: Path, request: pytest.FixtureRequest) -> tuple[Path, dict]:
    package, manifest = _make_package(tmp_path, visual_review="approved")
    manifest["figure"]["kind"] = request.param
    manifest["visual_review"] = {
        "status": "approved",
        "reviewer": "test-reviewer",
        "passes": 4,
        "checks": ["final-size labels", "editable text"],
        "remaining_defects": [],
        "evidence": ["exports/qa_fixture_preview.png"],
    }
    return package, manifest


@pytest.mark.parametrize("passes", [1, 3, 4, 12])
def test_diagram_review_accepts_actual_positive_pass_count(approved_diagram_package, passes) -> None:
    package, manifest = approved_diagram_package
    manifest["visual_review"]["passes"] = passes
    issues = run_qa(package, manifest, publication=True)
    # This fixture deliberately has unrelated export defects; isolate the review contract.
    assert not [issue for issue in issues if issue.code.startswith("FLOW_REVIEW")]
    assert manifest["visual_review"]["passes"] == passes


@pytest.mark.parametrize("passes", [None, 0, -1, "4", 4.0, True, False])
def test_diagram_review_rejects_invalid_pass_count(approved_diagram_package, passes) -> None:
    package, manifest = approved_diagram_package
    manifest["visual_review"]["passes"] = passes
    issues = run_qa(package, manifest, publication=True)
    assert any(issue.code == "FLOW_REVIEW_PASSES_INVALID" and issue.severity == "P1" for issue in issues)


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("reviewer", "", "FLOW_REVIEWER_MISSING"),
        ("checks", [], "FLOW_REVIEW_CHECKS_MISSING"),
        ("evidence", [], "FLOW_REVIEW_EVIDENCE_MISSING"),
        ("evidence", ["exports/absent.png"], "FLOW_REVIEW_EVIDENCE_MISSING"),
        ("remaining_defects", None, "FLOW_REVIEW_DEFECT_LOG_MISSING"),
        ("remaining_defects", ["clipped label"], "FLOW_REVIEW_DEFECTS_OPEN"),
    ],
)
def test_later_review_pass_does_not_waive_other_requirements(approved_diagram_package, field, value, code) -> None:
    package, manifest = approved_diagram_package
    manifest["visual_review"][field] = value
    issues = run_qa(package, manifest, publication=True)
    assert any(issue.code == code and issue.severity == "P1" for issue in issues)
    assert has_blocking_issues(issues)


def test_branch_join_aligns_shared_bend_columns_without_overlapping_terminal_segments() -> None:
    nodes = [
        LayoutNode("source", min_width=28, min_height=14),
        LayoutNode("clinical", min_width=28, min_height=14),
        LayoutNode("imaging", min_width=28, min_height=14),
        LayoutNode("merge", min_width=32, min_height=16),
    ]
    edges = [
        LayoutEdge("source", "clinical", id="source-clinical"),
        LayoutEdge("source", "imaging", id="source-imaging"),
        LayoutEdge("clinical", "merge", id="clinical-merge"),
        LayoutEdge("imaging", "merge", id="imaging-merge"),
    ]
    result = layout_diagram(nodes, edges, LayoutOptions(topology="branch_join", direction="horizontal", rank_gap=8))
    routes = {route.edge_id: route for route in result.routes}
    assert all(route.corridor == "rank-gap-channel" for route in routes.values())
    assert {route.channel_count for route in routes.values()} == {2}
    assert routes["source-clinical"].points[1].x == routes["source-imaging"].points[1].x
    assert routes["clinical-merge"].points[1].x == routes["imaging-merge"].points[1].x
    assert routes["source-clinical"].points[2].x == routes["source-imaging"].points[2].x
    assert routes["clinical-merge"].points[2].x == routes["imaging-merge"].points[2].x


def test_aligned_nodes_use_direct_vertical_route() -> None:
    nodes = [
        LayoutNode("input", min_width=28, min_height=14),
        LayoutNode("output", min_width=32, min_height=16),
    ]
    edges = [LayoutEdge("input", "output", id="input-output")]
    result = layout_diagram(nodes, edges, LayoutOptions(topology="linear", direction="vertical", rank_gap=8))
    route = result.routes[0]
    assert route.corridor == "direct-vertical"
    assert len(route.points) == 2
    assert route.points[0].x == route.points[1].x


def test_vertical_hub_spoke_splits_overlapping_terminal_projections() -> None:
    nodes = [LayoutNode(f"input_{index}", min_width=26, min_height=14) for index in range(5)]
    nodes.append(LayoutNode("hub", min_width=42, min_height=18, emphasis="primary"))
    edges = [LayoutEdge(f"input_{index}", "hub", id=f"input_{index}-hub") for index in range(5)]
    result = layout_diagram(nodes, edges, LayoutOptions(topology="hub_spoke", direction="vertical", rank_gap=8))
    routes = {route.edge_id: route for route in result.routes}
    channels = [route.points[1].y for route in routes.values() if route.corridor == "rank-gap-channel"]
    assert len(channels) == len(set(channels))
    assert routes["input_2-hub"].corridor == "direct-vertical"


def test_vertical_hub_spoke_uses_primary_ports_and_fan_in_channels() -> None:
    nodes = [LayoutNode(f"input_{index}", min_width=26, min_height=14) for index in range(5)]
    nodes.append(LayoutNode("hub", min_width=42, min_height=18, emphasis="primary"))
    edges = [LayoutEdge(f"input_{index}", "hub", id=f"input_{index}-hub") for index in range(5)]
    result = layout_diagram(nodes, edges, LayoutOptions(topology="hub_spoke", direction="vertical", rank_gap=8))
    assert all(route.source_port == "bottom" and route.target_port == "top" for route in result.routes)
    assert {route.channel_count for route in result.routes} == {5}
    terminal_x = [route.points[-1].x for route in result.routes]
    assert len(set(terminal_x)) == 5


def test_vertical_hub_fanout_uses_symmetric_elbow_rows_without_shared_segments() -> None:
    nodes = [LayoutNode("service", min_width=38, min_height=18, emphasis="primary")]
    nodes.extend(LayoutNode(name, min_width=28, min_height=16) for name in ("archive", "train", "review", "audit"))
    edges = [LayoutEdge("service", target, id=f"service-{target}") for target in ("archive", "train", "review", "audit")]
    result = layout_diagram(nodes, edges, LayoutOptions(topology="hub_spoke", direction="vertical", rank_gap=12))
    routes = {route.edge_id: route for route in result.routes}
    target_order = [node.id for node in sorted(result.nodes, key=lambda node: node.center.x) if node.id != "service"]
    rows = [routes[f"service-{target}"].points[1].y for target in target_order]
    assert rows[0] == rows[-1]
    assert rows[1] == rows[-2]
    assert routes["service-archive"].corridor == "hub-symmetric-channel"
    assert all(route.source_port == "bottom" and route.target_port == "top" for route in routes.values())


def test_vertical_mixed_port_route_leaves_side_before_descending() -> None:
    nodes = [
        LayoutNode("infer", min_width=25, min_height=16),
        LayoutNode("audit", min_width=25, min_height=16),
        LayoutNode("publish", min_width=31, min_height=18),
    ]
    edges = [LayoutEdge("infer", "publish", id="trace", source_port="right", target_port="top")]
    result = layout_diagram(nodes, edges, LayoutOptions(topology="swimlane", direction="vertical", rank_gap=12))
    route = result.routes[0]
    assert route.corridor == "external-right"
    assert route.points[1].x > max(node.right for node in result.nodes)
    assert all(point.x > result.node_map["audit"].right for point in route.points[1:-1])


def test_reference_gallery_has_traceable_licensed_assets() -> None:
    gallery = Path(__file__).resolve().parents[1] / "assets" / "reference-gallery"
    ledger = json.loads((gallery / "gallery.json").read_text(encoding="utf-8"))

    assert ledger["schema_version"] == "1"
    assert ledger["entries"]
    assert {"CC-BY-4.0", "MIT"}.issubset({entry["rights"]["license_id"] for entry in ledger["entries"]})

    for entry in ledger["entries"]:
        asset = (gallery / entry["asset"]).resolve()
        assert gallery.resolve() in asset.parents
        assert asset.is_file()
        assert hashlib.sha256(asset.read_bytes()).hexdigest() == entry["sha256"]
        assert entry["rights"]["license_url"]
        assert entry["rights"]["attribution"]
        source = entry["source"]
        assert any(source.get(key) for key in ("source_url", "article_url", "local_source"))
        if source.get("local_source"):
            assert (gallery / source["local_source"]).is_file()
            if source.get("data"):
                assert (gallery / source["data"]).is_file()
        else:
            assert source["revision"]
            assert source["retrieved_at"]
        assert "figures4papers" not in json.dumps(source).lower()
        assert "academic-figures-drawer" not in json.dumps(source).lower()


def test_scientific_text_markup_supports_chemical_scripts_and_math_without_mutating_identifiers() -> None:
    assert to_unicode_scripts("CO_2 + H_{2}O") == "CO₂ + H₂O"
    assert to_drawio_html("CO_2 + H_{2}O") == "CO<sub>2</sub> + H<sub>2</sub>O"
    assert to_matplotlib_text("$x_i^2$") == "$x_i^2$"
    assert to_unicode_scripts("x^2") == "x²"
    assert to_matplotlib_text("x^{max}").startswith("$x^{max}$")
    assert to_unicode_scripts("train_test") == "train_test"


def test_svg_scientific_text_uses_editable_baseline_shift_spans() -> None:
    parent = ET.Element("g")
    _append_text(parent, ["CO_2 + x^2"], 20.0, 10.0, "DejaVu Sans", 8.0)
    text = parent.find("text")
    assert text is not None
    scripts = text.findall("tspan/tspan")
    assert [item.attrib.get("baseline-shift") for item in scripts] == ["sub", "super"]
    assert "CO" in "".join(text.itertext()) and "x" in "".join(text.itertext())
    assert [item.text for item in scripts] == ["2", "2"]
