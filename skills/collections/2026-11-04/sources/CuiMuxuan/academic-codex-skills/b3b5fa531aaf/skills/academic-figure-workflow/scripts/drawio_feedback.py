"""Compare a manually edited Draw.io file with a generated canonical source.

This is a review aid, not a renderer. It reports stable semantic ids, local
geometry, port style fields, and explicit waypoint changes so a reviewer can
promote deliberate edits into FigureSpec/layout rules without replacing the
user's Draw.io file.
"""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path


STYLE_KEYS = ("exitX", "exitY", "entryX", "entryY", "entryPerimeter", "exitPerimeter", "edgeStyle", "dashed")


def _cells(path: Path) -> dict[str, ET.Element]:
    root = ET.parse(path).getroot()
    return {cell.attrib["id"]: cell for cell in root.iter() if cell.tag.rsplit("}", 1)[-1] == "mxCell" and cell.attrib.get("id")}


def _geometry(cell: ET.Element) -> dict[str, float]:
    geometry = next((child for child in cell if child.tag.rsplit("}", 1)[-1] == "mxGeometry"), None)
    if geometry is None:
        return {}
    result: dict[str, float] = {}
    for key in ("x", "y", "width", "height"):
        value = geometry.attrib.get(key)
        if value is not None:
            try:
                result[key] = round(float(value), 3)
            except ValueError:
                pass
    return result


def _waypoints(cell: ET.Element) -> list[dict[str, float]]:
    geometry = next((child for child in cell if child.tag.rsplit("}", 1)[-1] == "mxGeometry"), None)
    if geometry is None:
        return []
    array = next((child for child in geometry if child.tag.rsplit("}", 1)[-1] == "Array" and child.attrib.get("as") == "points"), None)
    if array is None:
        return []
    points: list[dict[str, float]] = []
    for point in array:
        if point.tag.rsplit("}", 1)[-1] != "mxPoint":
            continue
        try:
            points.append({"x": round(float(point.attrib.get("x", "0")), 3), "y": round(float(point.attrib.get("y", "0")), 3)})
        except ValueError:
            continue
    return points


def _style_subset(cell: ET.Element) -> dict[str, str]:
    style = cell.attrib.get("style", "")
    values: dict[str, str] = {}
    for token in style.split(";"):
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        if key in STYLE_KEYS:
            values[key] = value
    return values


def _semantic(cell: ET.Element) -> str:
    return cell.attrib.get("data-node-id") or cell.attrib.get("data-edge-id") or cell.attrib.get("id", "")


def compare(canonical: Path, edited: Path) -> dict[str, object]:
    base, current = _cells(canonical), _cells(edited)
    changes: list[dict[str, object]] = []
    for cell_id in sorted(set(base) | set(current)):
        before, after = base.get(cell_id), current.get(cell_id)
        if before is None or after is None:
            changes.append({"id": cell_id, "semantic": _semantic(after or before), "change": "added" if before is None else "removed"})
            continue
        before_data = {"value": before.attrib.get("value", ""), "parent": before.attrib.get("parent", ""), "geometry": _geometry(before), "style": _style_subset(before), "waypoints": _waypoints(before)}
        after_data = {"value": after.attrib.get("value", ""), "parent": after.attrib.get("parent", ""), "geometry": _geometry(after), "style": _style_subset(after), "waypoints": _waypoints(after)}
        if before_data != after_data:
            changes.append({"id": cell_id, "semantic": _semantic(after), "before": before_data, "after": after_data})
    return {"canonical": str(canonical), "edited": str(edited), "change_count": len(changes), "changes": changes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical", type=Path, required=True)
    parser.add_argument("--edited", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = compare(args.canonical, args.edited)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
