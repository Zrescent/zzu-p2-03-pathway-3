#!/usr/bin/env python3
"""Deterministic evidence-ledger validation and pathway rendering.

This module intentionally does not parse literature or infer biological relations.
It renders only the supplied, evidence-linked JSON ledger.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

SCHEMA_VERSION = "1.0"
RENDERER_VERSION = "1.0.0"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")
RELATION_TYPES = {"activation", "inhibition", "binding", "modification", "transport"}
ENTITY_TYPES = {"gene", "protein", "family", "complex", "metabolite", "other"}
MARKERS = {
    "activation": "marker-activation",
    "inhibition": "marker-inhibition",
    "binding": "marker-binding",
    "modification": "marker-modification",
    "transport": "marker-transport",
}
RELATION_STYLE = {
    "activation": {"color": "#166534", "dash": "", "legend": "Activation"},
    "inhibition": {"color": "#b91c1c", "dash": "", "legend": "Inhibition"},
    "binding": {"color": "#1d4ed8", "dash": "", "legend": "Binding"},
    "modification": {"color": "#7e22ce", "dash": "10 4 2 4", "legend": "Modification"},
    "transport": {"color": "#a34b0b", "dash": "2 6", "legend": "Transport"},
}
LAYERS = [
    "layer-compartments",
    "layer-relations",
    "layer-entities",
    "layer-labels",
    "layer-legend",
]


class SpecValidationError(ValueError):
    """Raised when the evidence ledger cannot be rendered safely."""

    def __init__(self, errors: list[dict[str, str]], warnings: list[dict[str, str]] | None = None):
        super().__init__("Evidence ledger validation failed")
        self.errors = errors
        self.warnings = warnings or []


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)


def _err(errors: list[dict[str, str]], code: str, path: str, message: str) -> None:
    errors.append({"code": code, "path": path, "message": message})


def _warn(warnings: list[dict[str, str]], code: str, path: str, message: str) -> None:
    warnings.append({"code": code, "path": path, "message": message})


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(ID_RE.fullmatch(value))


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_evidence(
    items: Any,
    source_ids: set[str],
    path: str,
    errors: list[dict[str, str]],
) -> None:
    if not isinstance(items, list) or not items:
        _err(errors, "missing_evidence", path, "At least one evidence record is required")
        return
    for index, evidence in enumerate(items):
        epath = f"{path}[{index}]"
        if not isinstance(evidence, dict):
            _err(errors, "invalid_evidence", epath, "Evidence must be an object")
            continue
        source_id = evidence.get("source_id")
        if source_id not in source_ids:
            _err(errors, "unknown_source", f"{epath}.source_id", f"Unknown source_id: {source_id!r}")
        for field in ("locator", "quote"):
            if not isinstance(evidence.get(field), str) or not evidence.get(field).strip():
                _err(errors, "incomplete_evidence", f"{epath}.{field}", f"{field} must be non-empty")


def validate_spec(spec: Any) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    if not isinstance(spec, dict):
        return [{"code": "invalid_root", "path": "$", "message": "Ledger root must be an object"}], warnings
    if spec.get("schema_version") != SCHEMA_VERSION:
        _err(errors, "schema_version", "$.schema_version", f"Expected {SCHEMA_VERSION!r}")
    if not isinstance(spec.get("title"), str) or not spec.get("title", "").strip():
        _err(errors, "missing_title", "$.title", "A non-empty title is required")

    raw_sources = spec.get("sources")
    sources = raw_sources if isinstance(raw_sources, list) else []
    if not sources:
        _err(errors, "missing_sources", "$.sources", "At least one source is required")
    source_ids: set[str] = set()
    primary_count = 0
    for index, source in enumerate(sources):
        path = f"$.sources[{index}]"
        if not isinstance(source, dict):
            _err(errors, "invalid_source", path, "Source must be an object")
            continue
        source_id = source.get("id")
        if not _valid_id(source_id):
            _err(errors, "invalid_id", f"{path}.id", "Use an ASCII letter followed by letters, digits, . _ : or -")
        elif source_id in source_ids:
            _err(errors, "duplicate_id", f"{path}.id", f"Duplicate source ID: {source_id}")
        else:
            source_ids.add(source_id)
        if not isinstance(source.get("citation"), str) or not source.get("citation", "").strip():
            _err(errors, "missing_citation", f"{path}.citation", "Citation is required")
        kind = source.get("kind", "other")
        if kind not in {"primary", "review", "database", "other"}:
            _err(errors, "invalid_source_kind", f"{path}.kind", f"Unsupported source kind: {kind!r}")
        if kind == "primary":
            primary_count += 1
    if sources and primary_count == 0 and not spec.get("synthetic", False):
        _warn(warnings, "no_primary_source", "$.sources", "No primary research source is declared; justify the evidence scope")

    raw_compartments = spec.get("compartments", [])
    compartments = raw_compartments if isinstance(raw_compartments, list) else []
    if not isinstance(raw_compartments, list):
        _err(errors, "invalid_compartments", "$.compartments", "compartments must be an array")
    compartment_ids: set[str] = set()
    for index, compartment in enumerate(compartments):
        path = f"$.compartments[{index}]"
        if not isinstance(compartment, dict):
            _err(errors, "invalid_compartment", path, "Compartment must be an object")
            continue
        cid = compartment.get("id")
        if not _valid_id(cid):
            _err(errors, "invalid_id", f"{path}.id", "Invalid compartment ID")
        elif cid in compartment_ids:
            _err(errors, "duplicate_id", f"{path}.id", f"Duplicate compartment ID: {cid}")
        else:
            compartment_ids.add(cid)
        if not isinstance(compartment.get("label"), str) or not compartment.get("label", "").strip():
            _err(errors, "missing_compartment_label", f"{path}.label", "Compartment label is required")
        for field in ("x", "y", "width", "height"):
            if field in compartment and not _number(compartment[field]):
                _err(errors, "invalid_number", f"{path}.{field}", "Expected a finite number")
        if any(field in compartment for field in ("x", "y", "width", "height")) and not all(field in compartment for field in ("x", "y", "width", "height")):
            _err(errors, "incomplete_compartment_box", path, "Provide x, y, width and height together, or omit all four")

    raw_entities = spec.get("entities")
    entities = raw_entities if isinstance(raw_entities, list) else []
    if not entities:
        _err(errors, "missing_entities", "$.entities", "At least one entity is required")
    entity_ids: set[str] = set()
    identities: dict[tuple[str, str, str, str], str] = {}
    names: dict[str, list[str]] = {}
    compartments_by_entity: dict[str, str] = {}
    for index, entity in enumerate(entities):
        path = f"$.entities[{index}]"
        if not isinstance(entity, dict):
            _err(errors, "invalid_entity", path, "Entity must be an object")
            continue
        eid = entity.get("id")
        if not _valid_id(eid):
            _err(errors, "invalid_id", f"{path}.id", "Invalid entity ID")
            continue
        if eid in entity_ids:
            _err(errors, "duplicate_id", f"{path}.id", f"Duplicate entity ID: {eid}")
        entity_ids.add(eid)
        name = entity.get("name")
        kind = entity.get("kind")
        species = entity.get("species", "")
        compartment = entity.get("compartment", "")
        if not isinstance(name, str) or not name.strip():
            _err(errors, "missing_entity_name", f"{path}.name", "Original entity name is required")
            name = ""
        if kind not in ENTITY_TYPES:
            _err(errors, "invalid_entity_kind", f"{path}.kind", f"Unsupported kind: {kind!r}")
            kind = ""
        if not isinstance(species, str):
            _err(errors, "invalid_species", f"{path}.species", "species must be a string; use an empty string when unreported")
            species = ""
        if not species.strip():
            _warn(warnings, "species_unreported", f"{path}.species", f"Species is not reported for {eid}")
        if not isinstance(compartment, str):
            _err(errors, "invalid_compartment_reference", f"{path}.compartment", "compartment must be a string")
            compartment = ""
        if compartment and compartment not in compartment_ids:
            _err(errors, "unknown_compartment", f"{path}.compartment", f"Unknown compartment: {compartment}")
        if not compartment:
            _warn(warnings, "compartment_unreported", f"{path}.compartment", f"Compartment is not reported for {eid}")
        synonyms = entity.get("synonyms", [])
        if not isinstance(synonyms, list) or any(not isinstance(item, str) for item in synonyms):
            _err(errors, "invalid_synonyms", f"{path}.synonyms", "synonyms must be an array of strings")
        for field in ("x", "y"):
            if field in entity and not _number(entity[field]):
                _err(errors, "invalid_number", f"{path}.{field}", "Expected a finite number")
        if ("x" in entity) != ("y" in entity):
            _err(errors, "incomplete_position", path, "Entity x and y must be provided together")
        identity = (name.strip().casefold(), kind, species.strip().casefold(), compartment)
        if all(identity[:2]):
            if identity in identities:
                _err(
                    errors,
                    "duplicate_entity_identity",
                    path,
                    f"{eid} conflicts with {identities[identity]}: same name, kind, species and compartment",
                )
            else:
                identities[identity] = eid
        names.setdefault(name.strip().casefold(), []).append(eid)
        compartments_by_entity[eid] = compartment
        _validate_evidence(entity.get("evidence"), source_ids, f"{path}.evidence", errors)
    for same_name_ids in names.values():
        if len(same_name_ids) > 1:
            _warn(
                warnings,
                "shared_display_name",
                "$.entities",
                "Shared name retained as distinct identities: " + ", ".join(same_name_ids),
            )

    raw_relations = spec.get("relations")
    relations = raw_relations if isinstance(raw_relations, list) else []
    if not relations:
        _err(errors, "missing_relations", "$.relations", "At least one relation is required")
    relation_ids: set[str] = set()
    for index, relation in enumerate(relations):
        path = f"$.relations[{index}]"
        if not isinstance(relation, dict):
            _err(errors, "invalid_relation", path, "Relation must be an object")
            continue
        rid = relation.get("id")
        if not _valid_id(rid):
            _err(errors, "invalid_id", f"{path}.id", "Invalid relation ID")
            continue
        if rid in relation_ids:
            _err(errors, "duplicate_id", f"{path}.id", f"Duplicate relation ID: {rid}")
        relation_ids.add(rid)
        source = relation.get("source")
        target = relation.get("target")
        if source not in entity_ids:
            _err(errors, "unknown_endpoint", f"{path}.source", f"Unknown source entity: {source!r}")
        if target not in entity_ids:
            _err(errors, "unknown_endpoint", f"{path}.target", f"Unknown target entity: {target!r}")
        rtype = relation.get("type")
        if rtype not in RELATION_TYPES:
            _err(errors, "invalid_relation_type", f"{path}.type", f"Unsupported relation type: {rtype!r}")
        if "directed" in relation and not isinstance(relation["directed"], bool):
            _err(errors, "invalid_direction", f"{path}.directed", "directed must be Boolean")
        if rtype != "binding" and relation.get("directed") is False:
            _err(errors, "invalid_direction", f"{path}.directed", "Only binding may be undirected; regulatory, modification and transport relations require a target")
        if "feedback" in relation and not isinstance(relation["feedback"], bool):
            _err(errors, "invalid_feedback", f"{path}.feedback", "feedback must be Boolean")
        if rtype == "modification" and not str(relation.get("label", "")).strip():
            _err(errors, "missing_modification_label", f"{path}.label", "Name the source-stated modification")
        if rtype == "transport" and source in compartments_by_entity and target in compartments_by_entity:
            source_compartment = compartments_by_entity[source]
            target_compartment = compartments_by_entity[target]
            if source_compartment and source_compartment == target_compartment:
                _err(errors, "transport_compartment", path, "Transport endpoints must have distinct reported compartments")
            if not source_compartment or not target_compartment:
                _warn(warnings, "transport_compartment_unreported", path, "Transport compartment direction needs manual review")
        route = relation.get("route", [])
        if not isinstance(route, list):
            _err(errors, "invalid_route", f"{path}.route", "route must be an array")
        else:
            for point_index, point in enumerate(route):
                if isinstance(point, dict):
                    valid_point = _number(point.get("x")) and _number(point.get("y"))
                else:
                    valid_point = isinstance(point, list) and len(point) == 2 and all(_number(v) for v in point)
                if not valid_point:
                    _err(errors, "invalid_route", f"{path}.route[{point_index}]", "Route point must contain finite x and y")
        if "curve" in relation and not _number(relation["curve"]):
            _err(errors, "invalid_number", f"{path}.curve", "curve must be finite")
        uncertainty = relation.get("uncertainty", "")
        if not isinstance(uncertainty, str):
            _err(errors, "invalid_uncertainty", f"{path}.uncertainty", "uncertainty must be a string")
        _validate_evidence(relation.get("evidence"), source_ids, f"{path}.evidence", errors)

    canvas = spec.get("canvas", {})
    if not isinstance(canvas, dict):
        _err(errors, "invalid_canvas", "$.canvas", "canvas must be an object")
    else:
        for field, minimum in (("width", 800), ("height", 600)):
            if field in canvas and (not _number(canvas[field]) or canvas[field] < minimum):
                _err(errors, "invalid_canvas", f"$.canvas.{field}", f"{field} must be at least {minimum}")
        if "png_scale" in canvas and (not _number(canvas["png_scale"]) or not 1 <= canvas["png_scale"] <= 4):
            _err(errors, "invalid_canvas", "$.canvas.png_scale", "png_scale must be between 1 and 4")
    return errors, warnings


def _display_width(text: str) -> int:
    return sum(2 if ord(char) > 255 else 1 for char in text)


def _wrap(text: str, width: int = 28) -> list[str]:
    lines: list[str] = []
    current = ""
    current_width = 0
    for char in text.strip():
        if char == "\n":
            lines.append(current)
            current, current_width = "", 0
            continue
        char_width = 2 if ord(char) > 255 else 1
        if current and current_width + char_width > width:
            lines.append(current)
            current, current_width = char, char_width
        else:
            current += char
            current_width += char_width
    if current or not lines:
        lines.append(current)
    return lines


def _x(value: Any) -> str:
    return escape(str(value), {'"': "&quot;"})


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def compute_layout(spec: dict[str, Any]) -> dict[str, Any]:
    """Compute deterministic center-based node and compartment geometry."""
    canvas = spec.get("canvas", {})
    width = float(canvas.get("width", 1500))
    entities = spec["entities"]
    compartments = [dict(item) for item in spec.get("compartments", [])]
    compartment_ids = {item["id"] for item in compartments}
    if any(not entity.get("compartment", "") for entity in entities) and "unassigned" not in compartment_ids:
        compartments.append({"id": "unassigned", "label": "Compartment not reported"})
    members: dict[str, list[dict[str, Any]]] = {item["id"]: [] for item in compartments}
    for entity in entities:
        members[entity.get("compartment") or "unassigned"].append(entity)

    boxes: dict[str, dict[str, float]] = {}
    derive: set[str] = set()
    cursor_y = 150.0
    for compartment in compartments:
        cid = compartment["id"]
        has_box = all(key in compartment for key in ("x", "y", "width", "height"))
        group = members.get(cid, [])
        if has_box:
            boxes[cid] = {key: float(compartment[key]) for key in ("x", "y", "width", "height")}
        elif group and all("x" in entity and "y" in entity for entity in group):
            derive.add(cid)
            boxes[cid] = {"x": 80.0, "y": cursor_y, "width": width - 160.0, "height": 200.0}
        else:
            columns = min(3, max(1, len(group)))
            rows = max(1, math.ceil(len(group) / columns))
            box_height = max(210.0, 85.0 + rows * 165.0)
            boxes[cid] = {"x": 80.0, "y": cursor_y, "width": width - 160.0, "height": box_height}
            cursor_y += box_height + 45.0

    nodes: dict[str, dict[str, Any]] = {}
    for compartment in compartments:
        cid = compartment["id"]
        group = members.get(cid, [])
        box = boxes[cid]
        columns = min(3, max(1, len(group)))
        auto_index = 0
        for entity in group:
            if "x" in entity and "y" in entity:
                x, y = float(entity["x"]), float(entity["y"])
            else:
                row, column = divmod(auto_index, columns)
                usable = max(1.0, box["width"] - 160.0)
                x = box["x"] + 80.0 + usable * (column + 0.5) / columns
                y = box["y"] + 115.0 + row * 165.0
                auto_index += 1
            nodes[entity["id"]] = {
                "x": x,
                "y": y,
                "width": 240.0,
                "height": 124.0,
                "entity": entity,
            }

    for compartment in compartments:
        cid = compartment["id"]
        group = members.get(cid, [])
        if not group:
            continue
        if cid in derive:
            left = min(nodes[item["id"]]["x"] - nodes[item["id"]]["width"] / 2 for item in group) - 55
            top = min(nodes[item["id"]]["y"] - nodes[item["id"]]["height"] / 2 for item in group) - 70
            right = max(nodes[item["id"]]["x"] + nodes[item["id"]]["width"] / 2 for item in group) + 55
            bottom = max(nodes[item["id"]]["y"] + nodes[item["id"]]["height"] / 2 for item in group) + 45
            boxes[cid] = {"x": left, "y": top, "width": right - left, "height": bottom - top}
    max_y = [cursor_y]
    max_y.extend(node["y"] + node["height"] / 2 + 50 for node in nodes.values())
    max_y.extend(box["y"] + box["height"] + 45 for box in boxes.values())
    height = max(float(canvas.get("height", 0)), max(max_y) + 235.0, 760.0)
    return {"width": width, "height": height, "nodes": nodes, "compartments": compartments, "boxes": boxes}


def _boundary(node: dict[str, Any], toward: tuple[float, float]) -> tuple[float, float]:
    dx, dy = toward[0] - node["x"], toward[1] - node["y"]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return node["x"], node["y"]
    scales = []
    if abs(dx) > 1e-9:
        scales.append((node["width"] / 2 + 3) / abs(dx))
    if abs(dy) > 1e-9:
        scales.append((node["height"] / 2 + 3) / abs(dy))
    scale = min(scales)
    return node["x"] + dx * scale, node["y"] + dy * scale


def _route_point(point: Any) -> tuple[float, float]:
    if isinstance(point, dict):
        return float(point["x"]), float(point["y"])
    return float(point[0]), float(point[1])


def relation_geometry(relation: dict[str, Any], nodes: dict[str, dict[str, Any]], curve: float = 0.0) -> dict[str, Any]:
    source = nodes[relation["source"]]
    target = nodes[relation["target"]]
    if relation["source"] == relation["target"]:
        start = (source["x"] + source["width"] / 2 + 3, source["y"] - 22)
        end = (source["x"] + source["width"] / 2 + 3, source["y"] + 22)
        c1 = (start[0] + 115, start[1] - 80)
        c2 = (end[0] + 115, end[1] + 80)
        d = f"M {_fmt(start[0])} {_fmt(start[1])} C {_fmt(c1[0])} {_fmt(c1[1])}, {_fmt(c2[0])} {_fmt(c2[1])}, {_fmt(end[0])} {_fmt(end[1])}"
        label = (source["x"] + source["width"] / 2 + 110, source["y"])
        return {"d": d, "start": start, "end": end, "label": label, "kind": "self"}
    route = [_route_point(point) for point in relation.get("route", [])]
    if route:
        start = _boundary(source, route[0])
        end = _boundary(target, route[-1])
        points = [start, *route, end]
        d = "M " + " L ".join(f"{_fmt(x)} {_fmt(y)}" for x, y in points)
        middle = points[len(points) // 2 - 1] if len(points) % 2 == 0 else points[len(points) // 2]
        return {"d": d, "start": start, "end": end, "label": middle, "kind": "route"}
    if curve:
        mx = (source["x"] + target["x"]) / 2
        my = (source["y"] + target["y"]) / 2
        dx, dy = target["x"] - source["x"], target["y"] - source["y"]
        length = max(1.0, math.hypot(dx, dy))
        control = (mx - dy / length * curve, my + dx / length * curve)
        start = _boundary(source, control)
        end = _boundary(target, control)
        d = f"M {_fmt(start[0])} {_fmt(start[1])} Q {_fmt(control[0])} {_fmt(control[1])} {_fmt(end[0])} {_fmt(end[1])}"
        label = ((start[0] + 2 * control[0] + end[0]) / 4, (start[1] + 2 * control[1] + end[1]) / 4)
        return {"d": d, "start": start, "end": end, "label": label, "kind": "curve"}
    start = _boundary(source, (target["x"], target["y"]))
    end = _boundary(target, (source["x"], source["y"]))
    d = f"M {_fmt(start[0])} {_fmt(start[1])} L {_fmt(end[0])} {_fmt(end[1])}"
    label = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2 - 10)
    return {"d": d, "start": start, "end": end, "label": label, "kind": "line"}


def _curve_map(spec: dict[str, Any]) -> dict[str, float]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for relation in spec["relations"]:
        key = tuple(sorted((relation["source"], relation["target"])))
        groups.setdefault(key, []).append(relation)
    curves: dict[str, float] = {}
    for (left, right), group in groups.items():
        group = sorted(group, key=lambda item: item["id"])
        reverse = left != right and any(r["source"] == right and r["target"] == left for r in group)
        for index, relation in enumerate(group):
            if "curve" in relation:
                curves[relation["id"]] = float(relation["curve"])
            elif relation.get("feedback", False):
                curves[relation["id"]] = 135.0 if index % 2 == 0 else -135.0
            elif len(group) > 1 or reverse:
                magnitude = 75.0 + 30.0 * (index // 2)
                curves[relation["id"]] = magnitude if index % 2 == 0 else -magnitude
            else:
                curves[relation["id"]] = 0.0
    return curves


def _marker_defs() -> str:
    return """
<defs>
  <marker id="marker-activation" markerWidth="14" markerHeight="14" refX="12" refY="7" viewBox="0 0 14 14" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M 1 1 L 12 7 L 1 13 z" fill="#166534"/></marker>
  <marker id="marker-inhibition" markerWidth="14" markerHeight="14" refX="12" refY="7" viewBox="0 0 14 14" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M 11 1 L 13 1 L 13 13 L 11 13 z" fill="#b91c1c"/></marker>
  <marker id="marker-binding" markerWidth="14" markerHeight="14" refX="12" refY="7" viewBox="0 0 14 14" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><circle cx="8" cy="7" r="4" fill="#ffffff" stroke="#1d4ed8" stroke-width="1.8"/></marker>
  <marker id="marker-modification" markerWidth="14" markerHeight="14" refX="12" refY="7" viewBox="0 0 14 14" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M 12 7 L 8 2 L 4 7 L 8 12 z" fill="#ffffff" stroke="#7e22ce" stroke-width="1.8"/></marker>
  <marker id="marker-transport" markerWidth="14" markerHeight="14" refX="11" refY="7" viewBox="0 0 14 14" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M 1 2 L 6 7 L 1 12 M 6 2 L 11 7 L 6 12" fill="none" stroke="#a34b0b" stroke-width="1.8"/></marker>
</defs>"""


def _entity_shape(entity: dict[str, Any], node: dict[str, Any]) -> str:
    x, y, w, h = node["x"], node["y"], node["width"], node["height"]
    left, top = x - w / 2, y - h / 2
    kind = entity["kind"]
    common = 'fill="#ffffff" stroke="#243447" stroke-width="1.8"'
    if kind == "gene":
        return f'<rect x="{_fmt(left)}" y="{_fmt(top)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="2" {common}/>'
    if kind == "protein":
        return f'<rect x="{_fmt(left)}" y="{_fmt(top)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="20" {common}/>'
    if kind == "family":
        points = f"{_fmt(left+18)},{_fmt(top)} {_fmt(left+w-18)},{_fmt(top)} {_fmt(left+w)},{_fmt(y)} {_fmt(left+w-18)},{_fmt(top+h)} {_fmt(left+18)},{_fmt(top+h)} {_fmt(left)},{_fmt(y)}"
        return f'<polygon points="{points}" {common}/>'
    if kind == "complex":
        return f'<rect x="{_fmt(left)}" y="{_fmt(top)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="12" {common}/><rect x="{_fmt(left+7)}" y="{_fmt(top+7)}" width="{_fmt(w-14)}" height="{_fmt(h-14)}" rx="8" fill="none" stroke="#64748b" stroke-width="1.2"/>'
    if kind == "metabolite":
        return f'<ellipse cx="{_fmt(x)}" cy="{_fmt(y)}" rx="{_fmt(w/2)}" ry="{_fmt(h/2)}" {common}/>'
    return f'<rect x="{_fmt(left)}" y="{_fmt(top)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="8" {common} stroke-dasharray="5 4"/>'


def _entity_label(entity: dict[str, Any], node: dict[str, Any]) -> str:
    name_lines = _wrap(entity["name"], 30)
    synonyms = entity.get("synonyms", [])
    synonym_lines = _wrap("Synonyms: " + ", ".join(synonyms), 42) if synonyms else []
    species = entity.get("species", "") or "species not reported"
    detail = f"{entity['kind']} · {species}"
    total_lines = len(name_lines) + len(synonym_lines)
    start_y = node["y"] - (total_lines * 19 + 18) / 2 + 8
    parts = [f'<g id="label-{_x(entity["id"])}" class="entity-label" data-entity-id="{_x(entity["id"])}" text-anchor="middle" pointer-events="none">']
    parts.append(f'<text x="{_fmt(node["x"])}" y="{_fmt(start_y)}" font-size="16" font-weight="700" fill="#111827">')
    for index, line in enumerate(name_lines):
        dy = "0" if index == 0 else "19"
        parts.append(f'<tspan x="{_fmt(node["x"])}" dy="{dy}">{_x(line)}</tspan>')
    parts.append("</text>")
    if synonym_lines:
        syn_y = start_y + len(name_lines) * 19 + 2
        parts.append(f'<text x="{_fmt(node["x"])}" y="{_fmt(syn_y)}" font-size="11" fill="#475569">')
        for index, line in enumerate(synonym_lines):
            dy = "0" if index == 0 else "14"
            parts.append(f'<tspan x="{_fmt(node["x"])}" dy="{dy}">{_x(line)}</tspan>')
        parts.append("</text>")
    detail_y = node["y"] + node["height"] / 2 - 13
    parts.append(f'<text x="{_fmt(node["x"])}" y="{_fmt(detail_y)}" font-size="11" fill="#475569">{_x(detail)}</text></g>')
    return "".join(parts)


def _legend_entity(kind: str, x: float, y: float) -> str:
    label = kind.capitalize()
    if kind == "metabolite":
        shape = f'<ellipse cx="{x}" cy="{y}" rx="18" ry="11" fill="#fff" stroke="#243447" stroke-width="1.4"/>'
    elif kind == "family":
        shape = f'<polygon points="{x-18},{y-11} {x+12},{y-11} {x+18},{y} {x+12},{y+11} {x-18},{y+11} {x-24},{y}" fill="#fff" stroke="#243447" stroke-width="1.4"/>'
    elif kind == "complex":
        shape = f'<rect x="{x-20}" y="{y-11}" width="40" height="22" rx="5" fill="#fff" stroke="#243447" stroke-width="1.4"/><rect x="{x-16}" y="{y-7}" width="32" height="14" rx="3" fill="none" stroke="#64748b"/>'
    else:
        rx = 7 if kind == "protein" else 1
        dash = ' stroke-dasharray="3 2"' if kind == "other" else ""
        shape = f'<rect x="{x-20}" y="{y-11}" width="40" height="22" rx="{rx}" fill="#fff" stroke="#243447" stroke-width="1.4"{dash}/>'
    return shape + f'<text x="{x+29}" y="{y+4}" font-size="12" fill="#334155">{label}</text>'


def render_svg(spec: dict[str, Any], layout: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    layout = layout or compute_layout(spec)
    width, height = layout["width"], layout["height"]
    nodes = layout["nodes"]
    curves = _curve_map(spec)
    geometry = {relation["id"]: relation_geometry(relation, nodes, curves[relation["id"]]) for relation in spec["relations"]}
    ledger_json = escape(json.dumps(spec, ensure_ascii=False, separators=(",", ":")))
    subtitle = (
        "Synthetic validation fixture; not published biological evidence. IDs and locators: mechanism.source.json"
        if spec.get("synthetic", False)
        else "Evidence-linked schematic only; no mechanism beyond the supplied published sources. IDs and locators: mechanism.source.json"
    )
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(width)}" height="{_fmt(height)}" viewBox="0 0 {_fmt(width)} {_fmt(height)}" role="img" aria-labelledby="figure-title figure-description">',
        f'<title id="figure-title">{_x(spec["title"])}</title>',
        '<desc id="figure-description">Evidence-linked biological mechanism diagram. Direction and uncertainty are encoded by distinct markers, line styles, labels and a ledger.</desc>',
        f'<metadata id="pathway-ledger">{ledger_json}</metadata>',
        _marker_defs(),
        f'<rect x="0" y="0" width="{_fmt(width)}" height="{_fmt(height)}" fill="#ffffff"/>',
        f'<text x="70" y="62" font-family="Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif" font-size="28" font-weight="700" fill="#102a43">{_x(spec["title"])}</text>',
        f'<text x="70" y="92" font-family="Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif" font-size="13" fill="#52606d">{_x(subtitle)}</text>',
        '<g font-family="Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif">',
        '<g id="layer-compartments">',
    ]
    palette = ["#eef6ff", "#f3f8ee", "#fff6e8", "#f7f1fb", "#eef8f7", "#f5f5f5"]
    for index, compartment in enumerate(layout["compartments"]):
        box = layout["boxes"][compartment["id"]]
        parts.append(f'<g id="compartment-{_x(compartment["id"])}" data-compartment-id="{_x(compartment["id"])}">')
        parts.append(f'<rect x="{_fmt(box["x"])}" y="{_fmt(box["y"])}" width="{_fmt(box["width"])}" height="{_fmt(box["height"])}" rx="18" fill="{palette[index % len(palette)]}" stroke="#9fb3c8" stroke-width="1.5"/>')
        parts.append(f'<text x="{_fmt(box["x"]+20)}" y="{_fmt(box["y"]+31)}" font-size="17" font-weight="700" fill="#334e68">{_x(compartment["label"])}</text></g>')
    parts.append('</g><g id="layer-relations" fill="none">')
    entity_by_id = {entity["id"]: entity for entity in spec["entities"]}
    for relation in spec["relations"]:
        rid, rtype = relation["id"], relation["type"]
        geom = geometry[rid]
        style = RELATION_STYLE[rtype]
        directed = relation.get("directed", rtype != "binding")
        marker_start = f' marker-start="url(#{MARKERS[rtype]})"' if rtype == "binding" and not directed else ""
        dash = f' stroke-dasharray="{style["dash"]}"' if style["dash"] else ""
        source_name = entity_by_id[relation["source"]]["name"]
        target_name = entity_by_id[relation["target"]]["name"]
        evidence_text = "; ".join(f'{item["source_id"]}: {item["locator"]}' for item in relation["evidence"])
        parts.append(f'<g id="relation-{_x(rid)}" class="relation relation-{_x(rtype)}" data-relation-id="{_x(rid)}" data-source="{_x(relation["source"])}" data-target="{_x(relation["target"])}" data-relation-type="{_x(rtype)}" data-directed="{str(directed).lower()}" data-feedback="{str(bool(relation.get("feedback", False))).lower()}">')
        parts.append(f'<title>{_x(rid)}: {_x(source_name)} → {_x(target_name)} | {_x(rtype)} | {_x(evidence_text)}</title>')
        path_attrs = (
            f'id="path-{_x(rid)}" d="{geom["d"]}" stroke="{style["color"]}" stroke-width="2.5"{dash} '
            f'marker-end="url(#{MARKERS[rtype]})"{marker_start} data-start-x="{_fmt(geom["start"][0])}" '
            f'data-start-y="{_fmt(geom["start"][1])}" data-end-x="{_fmt(geom["end"][0])}" data-end-y="{_fmt(geom["end"][1])}"'
        )
        parts.append(f'<path {path_attrs}/>')
        if relation.get("uncertainty"):
            parts.append(f'<path class="uncertainty-overlay" d="{geom["d"]}" stroke="#b45309" stroke-width="1.1" stroke-dasharray="2 7"/>')
        parts.append('</g>')
    parts.append('</g><g id="layer-entities">')
    for entity in spec["entities"]:
        eid = entity["id"]
        parts.append(f'<g id="entity-{_x(eid)}" class="entity" data-entity-id="{_x(eid)}" data-name="{_x(entity["name"])}" data-kind="{_x(entity["kind"])}" data-species="{_x(entity.get("species", ""))}" data-compartment="{_x(entity.get("compartment", ""))}">')
        evidence_text = "; ".join(f'{item["source_id"]}: {item["locator"]}' for item in entity["evidence"])
        parts.append(f'<title>{_x(eid)} | {_x(entity["name"])} | {_x(entity["kind"])} | {_x(evidence_text)}</title>')
        parts.append(_entity_shape(entity, nodes[eid]))
        parts.append('</g>')
    parts.append('</g><g id="layer-labels">')
    for entity in spec["entities"]:
        parts.append(_entity_label(entity, nodes[entity["id"]]))
    for relation in spec["relations"]:
        rid = relation["id"]
        label = str(relation.get("label", "")).strip()
        if relation.get("uncertainty"):
            label = (label + " " if label else "") + "?"
        if not label:
            continue
        x, y = geometry[rid]["label"]
        label_width = _display_width(label) * 7.4 + 14
        parts.append(f'<g class="relation-label" data-label-for="{_x(rid)}"><rect x="{_fmt(x-label_width/2)}" y="{_fmt(y-17)}" width="{_fmt(label_width)}" height="24" rx="4" fill="#ffffff" fill-opacity="0.94"/><text data-relation-id="{_x(rid)}" x="{_fmt(x)}" y="{_fmt(y)}" text-anchor="middle" font-size="13" font-weight="700" fill="{RELATION_STYLE[relation["type"]]["color"]}">{_x(label)}</text></g>')
        if relation.get("uncertainty"):
            parts.append(f'<desc>{_x(relation["uncertainty"])}</desc>')
    parts.append('</g><g id="layer-legend">')
    legend_y = height - 175
    parts.append(f'<rect x="70" y="{_fmt(legend_y-38)}" width="{_fmt(width-140)}" height="142" rx="14" fill="#f8fafc" stroke="#cbd5e1"/>')
    item_width = (width - 180) / 5
    for index, rtype in enumerate(("activation", "inhibition", "binding", "modification", "transport")):
        x1 = 100 + item_width * index
        x2 = x1 + 55
        style = RELATION_STYLE[rtype]
        dash = f' stroke-dasharray="{style["dash"]}"' if style["dash"] else ""
        start = ' marker-start="url(#marker-binding)"' if rtype == "binding" else ""
        parts.append(f'<g class="legend-relation" data-relation-type="{rtype}"><path d="M {_fmt(x1)} {_fmt(legend_y)} L {_fmt(x2)} {_fmt(legend_y)}" fill="none" stroke="{style["color"]}" stroke-width="2.4"{dash} marker-end="url(#{MARKERS[rtype]})"{start}/><text x="{_fmt(x1)}" y="{_fmt(legend_y+27)}" font-size="12" fill="#334155">{_x(style["legend"])}</text></g>')
    parts.append(f'<text x="100" y="{_fmt(legend_y+54)}" font-size="12" fill="#64748b">? + dotted overlay: source-level uncertainty; binding circles denote association, not regulation.</text>')
    entity_y = legend_y + 91
    for index, kind in enumerate(("gene", "protein", "family", "complex", "metabolite", "other")):
        parts.append(_legend_entity(kind, 120 + index * (width - 210) / 6, entity_y))
    parts.append('</g></g></svg>')
    layout = dict(layout)
    layout["relation_geometry"] = geometry
    return "\n".join(parts), layout


def export_outputs(svg_path: Path, png_path: Path, pdf_path: Path, png_scale: float = 2.0) -> None:
    try:
        import cairosvg
    except ImportError as exc:
        raise RuntimeError("CairoSVG is required: python -m pip install -r requirements.txt") from exc
    svg_bytes = svg_path.read_bytes()
    root = ET.fromstring(svg_bytes)
    width = float(root.attrib["width"])
    height = float(root.attrib["height"])
    png_tmp = png_path.with_suffix(".png.tmp")
    pdf_tmp = pdf_path.with_suffix(".pdf.tmp")
    try:
        cairosvg.svg2png(
            bytestring=svg_bytes,
            write_to=str(png_tmp),
            output_width=round(width * png_scale),
            output_height=round(height * png_scale),
        )
        cairosvg.svg2pdf(bytestring=svg_bytes, write_to=str(pdf_tmp))
        if not png_tmp.is_file() or not pdf_tmp.is_file():
            raise RuntimeError("Exporter did not create both PNG and PDF")
        png_tmp.replace(png_path)
        pdf_tmp.replace(pdf_path)
    finally:
        png_tmp.unlink(missing_ok=True)
        pdf_tmp.unlink(missing_ok=True)


def check_outputs(svg_path: Path, png_path: Path, pdf_path: Path, spec: dict[str, Any], layout: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    checks: dict[str, Any] = {}
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
        ns = {"s": "http://www.w3.org/2000/svg"}
        checks["svg_xml"] = True
        for layer in LAYERS:
            found = root.find(f".//s:g[@id='{layer}']", ns) is not None
            checks[f"layer:{layer}"] = found
            if not found:
                _err(errors, "missing_layer", svg_path.name, f"Missing {layer}")
        texts = root.findall(".//s:text", ns)
        checks["selectable_text_elements"] = len(texts)
        if len(texts) < len(spec["entities"]):
            _err(errors, "missing_text", svg_path.name, "Expected selectable entity labels")
        images = root.findall(".//s:image", ns)
        checks["raster_images_embedded"] = len(images)
        if images:
            _err(errors, "rasterized_svg", svg_path.name, "SVG must not embed a whole-page raster image")
        font_sizes = []
        for text in texts:
            if "font-size" in text.attrib:
                font_sizes.append(float(text.attrib["font-size"]))
        checks["minimum_explicit_font_size"] = min(font_sizes) if font_sizes else None
        if font_sizes and min(font_sizes) < 10:
            _err(errors, "font_too_small", svg_path.name, "Explicit font sizes must be at least 10 px")
        entity_groups = [item for item in root.findall(".//s:g[@data-entity-id]", ns) if item.attrib.get("class") == "entity"]
        checks["entity_count"] = len(entity_groups)
        if len(entity_groups) != len(spec["entities"]):
            _err(errors, "entity_count", svg_path.name, "Entity count differs from ledger")
        relation_groups = {item.attrib["data-relation-id"]: item for item in root.findall(".//s:g[@data-relation-id]", ns) if "data-relation-id" in item.attrib}
        for relation in spec["relations"]:
            rid = relation["id"]
            group = relation_groups.get(rid)
            if group is None:
                _err(errors, "missing_relation", rid, "Relation group missing")
                continue
            if group.attrib.get("data-source") != relation["source"] or group.attrib.get("data-target") != relation["target"]:
                _err(errors, "endpoint_binding", rid, "SVG source/target attributes differ from ledger")
            path = group.find("s:path", ns)
            if path is None:
                _err(errors, "missing_relation_path", rid, "Relation path missing")
                continue
            expected_marker = f"url(#{MARKERS[relation['type']]})"
            if path.attrib.get("marker-end") != expected_marker:
                _err(errors, "marker_mapping", rid, f"Expected marker-end {expected_marker}")
            directed = relation.get("directed", relation["type"] != "binding")
            expected_start = f"url(#{MARKERS['binding']})" if relation["type"] == "binding" and not directed else None
            if path.attrib.get("marker-start") != expected_start:
                _err(errors, "direction_marker", rid, "marker-start does not match direction semantics")
            geometry = layout["relation_geometry"][rid]
            actual_end = (float(path.attrib["data-end-x"]), float(path.attrib["data-end-y"]))
            if math.dist(actual_end, geometry["end"]) > 0.02:
                _err(errors, "endpoint_geometry", rid, "Rendered end differs from computed target boundary")
        node_items = list(layout["nodes"].items())
        overlaps = []
        for index, (left_id, left) in enumerate(node_items):
            for right_id, right in node_items[index + 1:]:
                dx = abs(left["x"] - right["x"])
                dy = abs(left["y"] - right["y"])
                if dx < (left["width"] + right["width"]) / 2 and dy < (left["height"] + right["height"]) / 2:
                    overlaps.append([left_id, right_id])
        checks["node_overlaps"] = overlaps
        if overlaps:
            _err(errors, "node_overlap", svg_path.name, f"Overlapping nodes: {overlaps}")
        out_of_bounds = []
        for eid, node in layout["nodes"].items():
            if node["x"] - node["width"] / 2 < 0 or node["x"] + node["width"] / 2 > layout["width"] or node["y"] - node["height"] / 2 < 0 or node["y"] + node["height"] / 2 > layout["height"]:
                out_of_bounds.append(eid)
        checks["out_of_bounds_entities"] = out_of_bounds
        if out_of_bounds:
            _err(errors, "canvas_crop", svg_path.name, f"Entities outside canvas: {out_of_bounds}")
    except (ET.ParseError, OSError, KeyError, ValueError) as exc:
        _err(errors, "svg_check_failed", svg_path.name, str(exc))

    try:
        data = png_path.read_bytes()
        expected_signature = b"\x89PNG\r\n\x1a\n"
        checks["png_signature"] = data.startswith(expected_signature)
        if not checks["png_signature"]:
            _err(errors, "png_signature", png_path.name, "Not a real PNG file")
        if len(data) < 33:
            _err(errors, "png_truncated", png_path.name, "PNG is truncated")
        else:
            png_width = int.from_bytes(data[16:20], "big")
            png_height = int.from_bytes(data[20:24], "big")
            checks["png_dimensions"] = [png_width, png_height]
            expected_width = round(layout["width"] * float(spec.get("canvas", {}).get("png_scale", 2.0)))
            expected_height = round(layout["height"] * float(spec.get("canvas", {}).get("png_scale", 2.0)))
            checks["png_expected_dimensions"] = [expected_width, expected_height]
            if [png_width, png_height] != [expected_width, expected_height]:
                _err(errors, "png_dimensions", png_path.name, "PNG dimensions differ from SVG and requested scale")
        checks["png_bytes"] = len(data)
    except OSError as exc:
        _err(errors, "png_check_failed", png_path.name, str(exc))
    try:
        data = pdf_path.read_bytes()
        checks["pdf_signature"] = data.startswith(b"%PDF-")
        checks["pdf_eof"] = b"%%EOF" in data[-2048:]
        checks["pdf_page_markers"] = len(re.findall(rb"/Type\s*/Page\b", data))
        checks["pdf_bytes"] = len(data)
        if not checks["pdf_signature"] or not checks["pdf_eof"]:
            _err(errors, "pdf_signature", pdf_path.name, "PDF header or EOF marker missing")
        if checks["pdf_page_markers"] < 1:
            _warn(warnings, "pdf_page_count", pdf_path.name, "No uncompressed page marker; inspect with a PDF reader")
    except OSError as exc:
        _err(errors, "pdf_check_failed", pdf_path.name, str(exc))
    checks["passed"] = not errors
    return {"passed": not errors, "errors": errors, "warnings": warnings, "checks": checks}
