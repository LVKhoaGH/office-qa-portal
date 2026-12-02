"""Run the skill's DOCXSchemaValidator and turn its console output into structured results."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import core  # noqa: F401
from core.paths import get_resource_path
from validators import DOCXSchemaValidator  # type: ignore


def _capture(fn) -> tuple[bool, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            ok = bool(fn())
        except Exception as exc:  # noqa: BLE001
            ok = False
            buf.write(f"Exception: {type(exc).__name__}: {exc}")
    return ok, buf.getvalue().strip()


def make_validator(unpacked: Path, original: Path | None) -> DOCXSchemaValidator:
    v = DOCXSchemaValidator(unpacked, original, verbose=False)
    v.schemas_dir = get_resource_path("schemas")      # works inside PyInstaller --onefile
    return v


CHECKS = [
    ("XML well-formed", "validate_xml"),
    ("Namespaces / mc:Ignorable", "validate_namespaces"),
    ("Unique IDs", "validate_unique_ids"),
    ("File references (.rels)", "validate_file_references"),
    ("[Content_Types].xml", "validate_content_types"),
    ("xml:space=preserve", "validate_whitespace_preservation"),
    ("<w:del> không chứa <w:t>", "validate_deletions"),
    ("<w:ins> không chứa <w:delText>", "validate_insertions"),
    ("Relationship IDs", "validate_all_relationship_ids"),
    ("paraId / durableId", "validate_id_constraints"),
    ("Comment markers", "validate_comment_markers"),
    ("Style IDs", "validate_style_ids"),
]


def run_validation(v: DOCXSchemaValidator, unpacked: Path) -> tuple[list[dict], list[dict], str]:
    checks, parts = [], []
    for label, method in CHECKS:
        ok, out = _capture(getattr(v, method))
        checks.append({"name": label, "status": "pass" if ok else "fail", "detail": out[:1500]})

    for xml_file in sorted(v.xml_files):
        rel = xml_file.relative_to(unpacked).as_posix()
        if v._get_schema_path(xml_file) is None:
            parts.append({"part": rel, "status": "skip", "detail": "Không có schema tương ứng"})
            continue
        ok, errs = v._validate_single_file_xsd(xml_file.resolve(), unpacked.resolve())
        if ok:
            parts.append({"part": rel, "status": "pass", "detail": ""})
            continue
        _, new_errors = v.validate_file_against_xsd(xml_file, verbose=False)
        if new_errors:
            parts.append({"part": rel, "status": "fail", "detail": "\n".join(sorted(new_errors)[:5])[:1200]})
        else:
            parts.append({"part": rel, "status": "warn",
                          "detail": f"{len(errs or [])} lỗi schema đã có sẵn trong file gốc (không do pipeline gây ra)"})
    statuses = {c["status"] for c in checks} | {p["status"] for p in parts}
    verdict = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    return checks, parts, verdict
