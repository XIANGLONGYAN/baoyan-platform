"""Clean-room architecture-figure policy and semantic normalization.

The public academic-figures-drawer workflow separates an overview (input ->
transformation -> contribution -> output) from optional module detail.  This
module implements that idea as a small, dependency-free policy layer.  It does
not copy upstream code or assets: it only turns architecture intent into the
rank/order metadata consumed by the shared orthogonal layout engine.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable, Mapping


ARCHITECTURE_EDGE_KINDS = {"skip", "residual", "attention", "tensor"}


def _text(value: Any) -> str:
    return " ".join(str(value or "").replace("\r", "").split()).strip()


def _stage_key(value: Any) -> str:
    return _text(value).casefold().replace(" ", "_")


def _numeric(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def normalize_architecture_records(
    records: Iterable[Mapping[str, Any]],
    edges: Iterable[Mapping[str, Any]],
    architecture: Mapping[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return deterministic stage/order metadata and architecture diagnostics.

    ``stage`` (or ``stage_id``/``block``) is preferred over inferred graph
    depth.  Nodes in one stage share a rank and are ordered by explicit
    ``order`` followed by source order.  Tensor shape and repeat annotations
    are intentionally kept as display metadata so editable sources preserve
    the model's computational contract.
    """

    raw = [dict(record) for record in records if isinstance(record, Mapping)]
    config = dict(architecture or {})
    stage_names: list[str] = []
    stage_rank: dict[str, int] = {}
    declared = config.get("stages", [])
    if isinstance(declared, Mapping):
        declared = [{"id": key, **value} for key, value in declared.items() if isinstance(value, Mapping)]
    if isinstance(declared, list):
        for index, item in enumerate(declared):
            if isinstance(item, Mapping):
                key = _stage_key(item.get("id") or item.get("name") or item.get("label"))
                if key:
                    stage_names.append(key)
                    stage_rank[key] = _numeric(item.get("rank")) if _numeric(item.get("rank")) is not None else index
            else:
                key = _stage_key(item)
                if key:
                    stage_names.append(key)
                    stage_rank[key] = index

    for record in raw:
        key = _stage_key(record.get("stage") or record.get("stage_id") or record.get("block") or record.get("section"))
        if key and key not in stage_rank:
            stage_rank[key] = len(stage_rank)
            stage_names.append(key)

    # With no stage hints, preserve the graph's explicit rank or stable input
    # order. This keeps existing architecture specs backwards compatible.
    for index, record in enumerate(raw):
        stage = _stage_key(record.get("stage") or record.get("stage_id") or record.get("block") or record.get("section"))
        if stage:
            record["stage"] = stage
            if _numeric(record.get("rank")) is None:
                record["rank"] = stage_rank[stage]
        elif _numeric(record.get("rank")) is None and not stage_names:
            record["rank"] = index
        if _numeric(record.get("order")) is None:
            record["order"] = index

        tensor = _text(record.get("tensor") or record.get("tensor_shape") or record.get("shape_annotation"))
        if tensor:
            record["tensor_shape"] = tensor
        repeat = _numeric(record.get("repeat") or record.get("repeats") or record.get("depth"))
        if repeat is not None and repeat > 1:
            record["repeat"] = repeat
        module = _text(record.get("module") or record.get("module_id") or record.get("operator"))
        if module:
            record["module"] = module

    # Stable within-stage ordering prevents arbitrary YAML edge order from
    # moving parallel branches between builds.
    buckets: dict[int, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, record in enumerate(raw):
        rank = _numeric(record.get("rank")) or 0
        buckets[rank].append((index, record))
    for rank, values in buckets.items():
        values.sort(key=lambda item: (_numeric(item[1].get("order")) or 0, item[0], _text(item[1].get("id"))))
        for order, (_, record) in enumerate(values):
            record["order"] = order

    return raw, {
        "stages": stage_names,
        "stage_count": len(stage_names),
        "has_tensor_annotations": any(bool(record.get("tensor_shape")) for record in raw),
        "has_repeated_blocks": any(_numeric(record.get("repeat")) for record in raw),
        "edge_semantics": sorted({str(record.get("kind") or "success").strip().lower() for record in edges if isinstance(record, Mapping)}),
    }


def architecture_layout_defaults(architecture: Mapping[str, Any] | None, *, style_name: str) -> dict[str, float]:
    """Return less-compressed defaults for model architectures."""

    config = dict(architecture or {})
    dense = bool(config.get("dense") or config.get("compact"))
    return {
        "node_gap_mm": float(config.get("module_gap_mm", 7.0 if dense else 8.0)),
        "rank_gap_mm": float(config.get("stage_gap_mm", 6.0 if dense else 6.0)),
        "channel_gap_mm": float(config.get("channel_gap_mm", 7.0)),
    }


__all__ = [
    "ARCHITECTURE_EDGE_KINDS",
    "architecture_layout_defaults",
    "normalize_architecture_records",
]
