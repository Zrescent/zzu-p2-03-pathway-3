#!/usr/bin/env python3
"""Run an evidence-linked pathway case and write the output contract result."""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pathway import (
    RENDERER_VERSION,
    SCHEMA_VERSION,
    check_outputs,
    compute_layout,
    export_outputs,
    load_json,
    render_svg,
    sha256_bytes,
    sha256_file,
    validate_spec,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, (str, int, float))]


def _safe_basename(value: str) -> bool:
    return bool(value) and value not in {".", ".."} and Path(value).name == value and "/" not in value and "\\" not in value


def _file_record(path: Path, output_dir: Path) -> dict[str, Any]:
    media_types = {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".pdf": "application/pdf",
        ".json": "application/json",
    }
    return {
        "path": path.relative_to(output_dir).as_posix(),
        "media_type": media_types.get(path.suffix.lower(), "application/octet-stream"),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _base_result(case: dict[str, Any], case_path: Path, task_path: Path, spec_path: Path | None) -> dict[str, Any]:
    return {
        "case_id": copy.deepcopy(case.get("case_id")) if isinstance(case, dict) else None,
        "output_contract": copy.deepcopy(case.get("output_contract")) if isinstance(case, dict) else None,
        "status": "running",
        "main_result": {},
        "files": [],
        "sources": [],
        "limitations": [],
        "uncertainties": [],
        "human_review_required": [],
        "changes": [],
        "errors": [],
        "warnings": [],
        "version": {"skill": RENDERER_VERSION, "ledger_schema": SCHEMA_VERSION},
        "inputs": {
            "case_path": str(case_path),
            "task_path": str(task_path),
            "spec_path": str(spec_path) if spec_path else None,
        },
        "updated_at": _now(),
    }


def _finalize_files(result: dict[str, Any], output_dir: Path, basename: str) -> None:
    candidates = [
        output_dir / f"{basename}.svg",
        output_dir / f"{basename}.png",
        output_dir / f"{basename}.pdf",
        output_dir / f"{basename}.source.json",
        output_dir / "export-checks.json",
    ]
    result["files"] = [_file_record(path, output_dir) for path in candidates if path.is_file()]
    if (output_dir / f"{basename}.svg").is_file():
        result["main_result"] = {
            "svg": f"{basename}.svg",
            "png": f"{basename}.png" if (output_dir / f"{basename}.png").is_file() else None,
            "pdf": f"{basename}.pdf" if (output_dir / f"{basename}.pdf").is_file() else None,
            "evidence_ledger": f"{basename}.source.json" if (output_dir / f"{basename}.source.json").is_file() else None,
        }


def _verify_sources(spec: dict[str, Any], spec_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    verified: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    input_dir = Path("/input")
    for source in spec.get("sources", []):
        record = copy.deepcopy(source)
        local_path = source.get("local_path", "")
        if local_path:
            raw = Path(local_path)
            candidates = [raw] if raw.is_absolute() else [spec_path.parent / raw, input_dir / raw]
            resolved = next((candidate.resolve() for candidate in candidates if candidate.is_file()), None)
            if resolved is None:
                errors.append({
                    "code": "missing_source_material",
                    "path": f"source:{source.get('id')}",
                    "message": f"Declared local material is not readable: {local_path}",
                })
                record["material_status"] = "missing"
            else:
                record["material_status"] = "read_for_hash"
                record["sha256"] = sha256_file(resolved)
                record["resolved_path"] = str(resolved)
        else:
            record["material_status"] = "no_local_file_declared"
        verified.append(record)
    return verified, errors


def run(args: argparse.Namespace) -> int:
    case_path = Path(args.case)
    task_path = Path(args.task)
    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    basename = args.basename
    case: dict[str, Any] = {}
    spec_path = Path(args.spec) if args.spec else None
    result = _base_result(case, case_path, task_path, spec_path)
    result_path = output_dir / "result.json"
    _write_json_atomic(result_path, result)
    if not _safe_basename(basename):
        result["status"] = "failed"
        result["errors"].append({"code": "invalid_basename", "message": "basename must be a single safe filename stem"})
        _write_json_atomic(result_path, result)
        return 2

    try:
        loaded_case = load_json(case_path)
        if not isinstance(loaded_case, dict):
            raise ValueError("case.json root must be an object")
        case = loaded_case
        result = _base_result(case, case_path, task_path, spec_path)
        case_bytes = case_path.read_bytes()
        result["inputs"]["case_sha256"] = sha256_bytes(case_bytes)
        if "case_id" not in case:
            result["errors"].append({"code": "missing_case_id", "message": "case.json has no case_id"})
        if "output_contract" not in case:
            result["errors"].append({"code": "missing_output_contract", "message": "case.json has no output_contract"})
        task_bytes = task_path.read_bytes()
        result["inputs"]["task_sha256"] = sha256_bytes(task_bytes)
        result["inputs"]["task_bytes"] = len(task_bytes)
        _write_json_atomic(result_path, result)
        if result["errors"]:
            result["status"] = "failed"
            _write_json_atomic(result_path, result)
            return 2

        if spec_path is None:
            candidates = [work_dir / "diagram.json", case_path.parent / "diagram.json", case_path.parent / "mechanism.json"]
            spec_path = next((candidate for candidate in candidates if candidate.is_file()), None)
            result["inputs"]["spec_path"] = str(spec_path) if spec_path else None
        if spec_path is None or not spec_path.is_file():
            result["status"] = "failed"
            result["errors"].append({
                "code": "missing_spec",
                "message": "Create an evidence-linked diagram.json from the actual materials; no diagram was generated",
            })
            _write_json_atomic(result_path, result)
            return 2
        spec_bytes = spec_path.read_bytes()
        spec = load_json(spec_path)
        if not isinstance(spec, dict):
            raise ValueError("diagram ledger root must be an object")
        result["inputs"]["spec_sha256"] = sha256_bytes(spec_bytes)
        result["synthetic"] = bool(spec.get("synthetic", False))
        result["changes"] = copy.deepcopy(spec.get("changes", [])) if isinstance(spec.get("changes", []), list) else []
        result["limitations"] = _string_list(spec.get("limitations", []))
        result["uncertainties"] = _string_list(spec.get("uncertainties", []))
        result["notes"] = _string_list(spec.get("notes", []))
        result["human_review_required"] = _string_list(spec.get("human_review_required", []))
        for relation in spec.get("relations", []) if isinstance(spec.get("relations"), list) else []:
            if isinstance(relation, dict) and relation.get("uncertainty"):
                result["uncertainties"].append(f"{relation.get('id')}: {relation['uncertainty']}")
                result["human_review_required"].append(f"Verify source-level uncertainty for relation {relation.get('id')}")
        result["sources"], source_errors = _verify_sources(spec, spec_path)
        errors, warnings = validate_spec(spec)
        result["errors"].extend(source_errors)
        result["errors"].extend(errors)
        result["warnings"].extend(warnings)
        source_output = output_dir / f"{basename}.source.json"
        if spec_path.resolve() != source_output.resolve():
            shutil.copyfile(spec_path, source_output)
        _write_json_atomic(result_path, result)
        if result["errors"]:
            result["status"] = "failed"
            _finalize_files(result, output_dir, basename)
            _write_json_atomic(result_path, result)
            return 2

        layout = compute_layout(spec)
        svg_text, layout = render_svg(spec, layout)
        svg_path = output_dir / f"{basename}.svg"
        png_path = output_dir / f"{basename}.png"
        pdf_path = output_dir / f"{basename}.pdf"
        svg_path.write_text(svg_text, encoding="utf-8")
        _finalize_files(result, output_dir, basename)
        _write_json_atomic(result_path, result)
        png_scale = float(spec.get("canvas", {}).get("png_scale", 2.0))
        export_outputs(svg_path, png_path, pdf_path, png_scale)
        report = check_outputs(svg_path, png_path, pdf_path, spec, layout)
        report["renderer_version"] = RENDERER_VERSION
        report["source_ledger_sha256"] = sha256_bytes(spec_bytes)
        report["rollback"] = f"Restore {basename}.source.json to {work_dir / 'diagram.json'} and rerun the same command"
        _write_json_atomic(output_dir / "export-checks.json", report)
        result["validation"] = report
        result["warnings"].extend(report["warnings"])
        result["errors"].extend(report["errors"])
        explicit_review = bool(_string_list(spec.get("human_review_required", [])))
        result["status"] = "failed" if result["errors"] else ("partial" if result["limitations"] or explicit_review else "success")
        result["completed_at"] = _now()
        _finalize_files(result, output_dir, basename)
        _write_json_atomic(result_path, result)
        return 0 if not result["errors"] else 3
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result["status"] = "failed"
        result["errors"].append({"code": "input_or_export_failure", "message": str(exc)})
        _finalize_files(result, output_dir, basename)
        _write_json_atomic(result_path, result)
        return 2
    except Exception as exc:  # Preserve a result for unexpected exporter/parser failures.
        result["status"] = "failed"
        result["errors"].append({"code": "unexpected_failure", "message": f"{type(exc).__name__}: {exc}"})
        (work_dir / "run-error.log").write_text(traceback.format_exc(), encoding="utf-8")
        _finalize_files(result, output_dir, basename)
        _write_json_atomic(result_path, result)
        return 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate and render an evidence-linked mechanism/pathway ledger")
    parser.add_argument("--case", default="/input/case.json", help="Path to case.json")
    parser.add_argument("--task", default="/input/task.md", help="Path to task.md")
    parser.add_argument("--spec", help="Path to diagram.json; defaults to work/input discovery")
    parser.add_argument("--work-dir", default="/app/work", help="Writable intermediate directory")
    parser.add_argument("--output-dir", default="/app/output", help="Deliverable directory")
    parser.add_argument("--basename", default="mechanism", help="Output filename stem, selected from the output contract")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
