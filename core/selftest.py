"""`OfficeQAPortal.exe --selftest` - proves that bundling (schemas, lxml, python-docx, child process) works."""
from __future__ import annotations

import traceback
from pathlib import Path

from .paths import app_data_dir


def run_selftest() -> int:
    log = app_data_dir() / "selftest.log"
    lines: list[str] = []
    ok = True
    try:
        from .jobs import JobManager
        from .workspace import Workspace
        from plugins import build_registry
        ws = Workspace()
        reg = build_registry()
        jm = JobManager(ws, reg)
        code = (
            "from docx import Document\n"
            "d = Document(); d.add_heading('Selftest', 1); t = d.add_table(rows=2, cols=2)\n"
            "t.cell(0,0).text='a'; d.add_paragraph('hello world')\n"
            "d.save('selftest.docx')\n")
        job = jm.create("word", "code", {"steps": {"format_a4": {"enabled": True}}})
        job.code = code
        jm.run_sync(job)
        snap = job.snapshot()
        lines.append(f"status={snap['status']} verdict={snap['verdict']} error={snap['error']}")
        for s in snap["steps"]:
            lines.append(f"  [{s['status']}] {s['label']} - {s['detail']}")
        ok = snap["status"] == "done" and snap["verdict"] in ("pass", "warn") and snap["can_download"]
        ws.cleanup_all()
    except Exception:  # noqa: BLE001
        ok = False
        lines.append(traceback.format_exc())
    lines.append("SELFTEST " + ("PASS" if ok else "FAIL"))
    log.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0 if ok else 1
