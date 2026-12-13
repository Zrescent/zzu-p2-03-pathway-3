#!/usr/bin/env python3
"""Synthetic acceptance tests for the standalone pathway Skill."""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

SVG_NS = {"s": "http://www.w3.org/2000/svg"}


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _audit_package(submission: Path) -> dict:
    files = [path for path in submission.rglob("*") if path.is_file() or path.is_symlink()]
    total = 0
    for path in files:
        _assert(not path.is_symlink(), f"Symbolic link is forbidden: {path}")
        data = path.read_bytes()
        data.decode("utf-8")
        _assert(len(data) <= 500 * 1024, f"File exceeds 500 KB: {path}")
        _assert("__pycache__" not in path.parts and path.suffix != ".pyc", f"Cache/binary file: {path}")
        total += len(data)
    _assert(len(files) <= 50, f"Too many package files: {len(files)}")
    _assert(total <= 2 * 1024 * 1024, f"Package exceeds 2 MiB: {total}")
    return {"file_count": len(files), "total_bytes": total, "utf8": True, "symlinks": 0}


def _invoke(installed: Path, input_dir: Path, run_dir: Path, expected_code: int) -> tuple[dict, Path]:
    work = run_dir / "work"
    output = run_dir / "output"
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "run.log"
    command = [
        sys.executable,
        str(installed / "scripts" / "run_case.py"),
        "--case",
        str(input_dir / "case.json"),
        "--task",
        str(input_dir / "task.md"),
        "--spec",
        str(input_dir / "diagram.json"),
        "--work-dir",
        str(work),
        "--output-dir",
        str(output),
        "--basename",
        "mechanism",
    ]
    with log_path.open("w", encoding="utf-8") as log:
        log.write("COMMAND: " + json.dumps(command, ensure_ascii=False) + "\n")
        log.flush()
        completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    result_path = output / "result.json"
    _assert(result_path.is_file(), f"result.json missing; see {log_path}")
    result = _load(result_path)
    _assert(completed.returncode == expected_code, f"Exit {completed.returncode}, expected {expected_code}; see {log_path}")
    case = _load(input_dir / "case.json")
    _assert(result["case_id"] == case["case_id"], "case_id was not preserved")
    _assert(result["output_contract"] == case["output_contract"], "output_contract fields changed")
    return result, output


def _relation(output: Path, rid: str):
    root = ET.parse(output / "mechanism.svg").getroot()
    group = root.find(f".//s:g[@id='relation-{rid}']", SVG_NS)
    _assert(group is not None, f"Missing relation {rid}")
    path = group.find("s:path", SVG_NS)
    _assert(path is not None, f"Missing path for {rid}")
    return root, group, path


def _normal_checks(result: dict, output: Path) -> dict:
    _assert(result["status"] in {"success", "partial"}, "Normal path did not complete")
    _assert(result["synthetic"] is True, "Synthetic flag missing")
    for suffix in ("svg", "png", "pdf", "source.json"):
        _assert((output / f"mechanism.{suffix}").is_file(), f"Missing {suffix}")
    png = (output / "mechanism.png").read_bytes()
    pdf = (output / "mechanism.pdf").read_bytes()
    _assert(png.startswith(b"\x89PNG\r\n\x1a\n"), "PNG signature is invalid")
    _assert(pdf.startswith(b"%PDF-") and b"%%EOF" in pdf[-2048:], "PDF signature/EOF is invalid")
    report = _load(output / "export-checks.json")
    _assert(report["passed"], f"Export checks failed: {report['errors']}")
    _assert(report["checks"]["png_dimensions"] == report["checks"]["png_expected_dimensions"], "PNG dimensions differ")
    root = ET.parse(output / "mechanism.svg").getroot()
    for layer in ("layer-compartments", "layer-relations", "layer-entities", "layer-labels", "layer-legend"):
        _assert(root.find(f".//s:g[@id='{layer}']", SVG_NS) is not None, f"Missing layer {layer}")
    _assert(len(root.findall(".//s:text", SVG_NS)) >= 20, "Selectable text is missing")
    _assert(not root.findall(".//s:image", SVG_NS), "SVG contains raster image")
    _, activation, activation_path = _relation(output, "r-act")
    _assert(activation.attrib["data-source"] == "A-protein", "Normal activation source changed")
    _assert(activation.attrib["data-target"] == "B-family", "Normal activation target changed")
    _assert(activation_path.attrib["marker-end"] == "url(#marker-activation)", "Activation marker incorrect")
    _assert("marker-start" not in activation_path.attrib, "Directed activation has a source marker")
    _, _, binding_path = _relation(output, "r-bind")
    _assert(binding_path.attrib.get("marker-start") == "url(#marker-binding)", "Undirected binding lacks source circle")
    _assert(binding_path.attrib.get("marker-end") == "url(#marker-binding)", "Undirected binding lacks target circle")
    _, _, modification_path = _relation(output, "r-mod")
    _assert(modification_path.attrib.get("stroke-dasharray") == "10 4 2 4", "Modification line style incorrect")
    _, transport, _ = _relation(output, "r-transport")
    _assert(transport.attrib["data-feedback"] == "true", "Explicit feedback flag lost")
    entities = [item for item in root.findall(".//s:g[@data-entity-id]", SVG_NS) if item.attrib.get("class") == "entity"]
    same_a = [item for item in entities if item.attrib["data-name"] == "A"]
    _assert(len(same_a) == 2, "Same-name gene/protein were merged or duplicated unexpectedly")
    _assert({item.attrib["data-kind"] for item in same_a} == {"gene", "protein"}, "Gene/protein identity not distinguished")
    _assert({item.attrib["data-kind"] for item in entities} == {"gene", "protein", "family", "complex"}, "Gene/protein/family/complex rendering coverage is incomplete")
    source_ids = {source["id"] for source in result["sources"]}
    _assert(source_ids == {"src-synthetic"}, "Source mapping changed")
    _assert(all(source.get("sha256") for source in result["sources"]), "Actual source material was not hashed")
    return {
        "status": result["status"],
        "png_dimensions": report["checks"]["png_dimensions"],
        "pdf_bytes": report["checks"]["pdf_bytes"],
        "entity_count": len(entities),
        "relation_count": 5,
        "same_name_identities": [item.attrib["data-entity-id"] for item in same_a],
    }


def _change_checks(normal_output: Path, changed_result: dict, changed_output: Path) -> dict:
    _assert(changed_result["status"] in {"success", "partial"}, "Changed path did not complete")
    _, normal_group, normal_path = _relation(normal_output, "r-act")
    _, changed_group, changed_path = _relation(changed_output, "r-act")
    _assert(normal_group.attrib["data-source"] == "A-protein" and normal_group.attrib["data-target"] == "B-family", "Baseline endpoints incorrect")
    _assert(changed_group.attrib["data-source"] == "B-family" and changed_group.attrib["data-target"] == "A-protein", "Endpoint reversal not propagated")
    normal_end = (float(normal_path.attrib["data-end-x"]), float(normal_path.attrib["data-end-y"]))
    changed_end = (float(changed_path.attrib["data-end-x"]), float(changed_path.attrib["data-end-y"]))
    a_center, b_center = (260.0, 320.0), (650.0, 250.0)
    _assert(math.dist(normal_end, b_center) < math.dist(normal_end, a_center), "Normal arrow does not end at B")
    _assert(math.dist(changed_end, a_center) < math.dist(changed_end, b_center), "Changed arrow does not end at A")
    _assert(normal_end != changed_end, "Endpoint coordinates did not change")
    _assert(changed_path.attrib["marker-end"] == "url(#marker-activation)", "Reversed relation lost target arrow")
    _assert("marker-start" not in changed_path.attrib, "Reversed relation incorrectly gained source arrow")
    _assert(changed_result["inputs"]["spec_sha256"] != _load(normal_output / "result.json")["inputs"]["spec_sha256"], "Changed ledger hash did not change")
    _assert(changed_result["changes"], "Endpoint reversal was not recorded in changes")
    return {"normal_end": normal_end, "changed_end": changed_end, "source": "B-family", "target": "A-protein"}


def _failure_checks(result: dict, output: Path, expected_error: str) -> dict:
    _assert(result["status"] == "failed", "Exception path did not fail explicitly")
    codes = {item["code"] for item in result["errors"]}
    _assert(expected_error in codes, f"Expected {expected_error}, got {codes}")
    for suffix in ("svg", "png", "pdf"):
        _assert(not (output / f"mechanism.{suffix}").exists(), f"Invalid input produced {suffix}")
    _assert((output / "mechanism.source.json").is_file(), "Invalid original ledger was not retained")
    return {"status": "failed", "expected_error": expected_error, "no_figure_exported": True}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checks-dir", default="../checks", help="Checks directory containing synthetic inputs")
    args = parser.parse_args()
    submission = Path(__file__).resolve().parents[1]
    checks = Path(args.checks_dir).resolve()
    _assert(checks.name == "checks" and checks.parent.name == "03-pathway-kimi2", "Refusing to write outside this task's checks directory")
    run_root = checks / "runs"
    if run_root.exists():
        _assert(run_root.parent == checks and run_root.name == "runs", "Unsafe cleanup target")
        shutil.rmtree(run_root)
    run_root.mkdir(parents=True)
    installed = run_root / "installed" / "weekly-skill"
    shutil.copytree(submission, installed, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    summary = {
        "synthetic_only": True,
        "installed_copy": str(installed),
        "package": _audit_package(submission),
        "tests": {},
    }
    try:
        normal_result, normal_output = _invoke(installed, checks / "normal", run_root / "normal", 0)
        summary["tests"]["normal"] = _normal_checks(normal_result, normal_output)
        changed_result, changed_output = _invoke(installed, checks / "change", run_root / "change", 0)
        summary["tests"]["endpoint_reversal"] = _change_checks(normal_output, changed_result, changed_output)
        conflict_result, conflict_output = _invoke(installed, checks / "conflict", run_root / "conflict", 2)
        summary["tests"]["same_name_conflict"] = _failure_checks(conflict_result, conflict_output, "duplicate_entity_identity")
        missing_result, missing_output = _invoke(installed, checks / "missing-evidence", run_root / "missing-evidence", 2)
        summary["tests"]["missing_evidence"] = _failure_checks(missing_result, missing_output, "missing_evidence")
        auto_input = run_root / "auto-layout-input"
        auto_input.mkdir(parents=True)
        for filename in ("task.md", "material.md"):
            shutil.copyfile(checks / "normal" / filename, auto_input / filename)
        auto_case = _load(checks / "normal" / "case.json")
        auto_case["case_id"] = "synthetic-auto-layout-001"
        (auto_input / "case.json").write_text(json.dumps(auto_case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        auto_spec = _load(checks / "normal" / "diagram.json")
        auto_spec["title"] = "Synthetic deterministic auto-layout"
        for entity in auto_spec["entities"]:
            entity.pop("x", None)
            entity.pop("y", None)
        for compartment in auto_spec["compartments"]:
            for field in ("x", "y", "width", "height"):
                compartment.pop(field, None)
        auto_spec["changes"] = [{"id": "change-auto-layout", "type": "coordinate_removal", "reason": "Verify deterministic fallback layout"}]
        (auto_input / "diagram.json").write_text(json.dumps(auto_spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        auto_result, auto_output = _invoke(installed, auto_input, run_root / "auto-layout", 0)
        auto_report = _load(auto_output / "export-checks.json")
        _assert(auto_report["passed"] and not auto_report["checks"]["node_overlaps"], "Automatic layout failed or overlapped")
        _assert(not auto_report["checks"]["out_of_bounds_entities"], "Automatic layout placed entities outside canvas")
        summary["tests"]["auto_layout"] = {"status": auto_result["status"], "node_overlaps": [], "out_of_bounds_entities": []}
        summary["passed"] = True
    except Exception as exc:
        summary["passed"] = False
        summary["failure"] = f"{type(exc).__name__}: {exc}"
        _write_summary(checks, summary)
        raise
    _write_summary(checks, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _write_summary(checks: Path, summary: dict) -> None:
    (checks / "selftest-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
