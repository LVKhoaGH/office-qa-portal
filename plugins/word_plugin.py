"""Word (.docx) plugin - phase 1, fully implemented."""
from __future__ import annotations

import shutil
from pathlib import Path

import core  # noqa: F401
from core.script_runner import run_script
from merge_runs import merge_runs as skill_merge_runs  # type: ignore  (vendored skill script)

from .base import OfficePlugin, OptionDef, PluginError, StepDef
from .word_ops import accept_changes as acc
from .word_ops import formatter, package, qa


class WordPlugin(OfficePlugin):
    id = "word"
    name = "Word .docx"
    icon = "📄"
    extensions = (".docx",)
    status = "ready"
    input_modes = ("upload", "code")
    description = "Accept changes → Merge runs → A4 Formatter → Validate OOXML (XSD). Chạy 100% offline."

    def steps(self) -> list[StepDef]:
        return [
            StepDef("accept_changes", "Accept Tracked Changes",
                    "Chấp nhận toàn bộ w:ins / w:del / move / thay đổi định dạng (pure Python, không cần LibreOffice)."),
            StepDef("merge_runs", "Clean & Merge XML Runs",
                    "Gộp <w:r> phân mảnh có cùng định dạng, xoá rsid/proofErr (merge_runs.py của skill)."),
            StepDef("format_a4", "Chuẩn hoá khổ A4 & lề", "Ép A4, đặt lề, co bảng/ảnh tràn lề.", default=False,
                    options=[
                        OptionDef("margins", "Lề", "select", "vn_admin",
                                  [("vn_admin", "VN hành chính (T2/D2/Trái3/Phải2 cm)"), ("normal", "Normal 2.54 cm"),
                                   ("narrow", "Narrow 1.27 cm"), ("keep", "Giữ nguyên lề hiện tại")]),
                        OptionDef("fix_tables", "Co bảng tràn lề", "checkbox", True),
                        OptionDef("fix_images", "Co ảnh inline tràn lề", "checkbox", True),
                        OptionDef("keep_orientation", "Giữ section nằm ngang (landscape)", "checkbox", True),
                    ]),
            StepDef("validate", "Kiểm định OOXML (XSD)",
                    "Đối chiếu từng part với schema Microsoft/ECMA, xuất PASS/WARN/FAIL.",
                    options=[OptionDef("auto_repair", "Tự sửa lỗi nhỏ (xml:space, durableId) trước khi kiểm", "checkbox", True)]),
        ]

    def check_input(self, path: Path) -> None:
        package.check_docx(path)

    # ------------------------------------------------------------------------------
    def run(self, job) -> None:
        plan = []
        if job.mode == "code":
            plan.append({"id": "run_code", "label": "Chạy mã python-docx (sandbox)"})
        plan.append({"id": "open", "label": "Đọc & kiểm tra gói .docx"})
        for s in self.steps():
            plan.append({"id": s.id, "label": s.label, "enabled": job.is_enabled(s.id)})
        job.init_steps(plan)

        # ---- 0. optional: execute pasted python-docx code -----------------------------
        if job.mode == "code":
            job.step_start("run_code")
            res = run_script(job.code, job.workdir / "script")
            log = (res.stdout + ("\n" + res.stderr if res.stderr else "")).strip()
            if not res.ok:
                job.step_end("run_code", "fail", res.error, log)
                job.verdict = "fail"
                raise PluginError(res.error)
            job.input_path = res.docx_path
            job.original_name = res.docx_path.name
            job.step_end("run_code", "pass", f"Đã tạo {res.docx_path.name}", log)

        src: Path = job.input_path
        stem = Path(job.original_name or src.name).stem
        unpacked = job.workdir / "unpacked"
        out = job.workdir / "out" / f"{stem}_QA_Verified.docx"

        # ---- open -------------------------------------------------------------------
        job.step_start("open")
        try:
            package.unpack(src, unpacked)
        except Exception as exc:
            job.step_end("open", "fail", str(exc))
            job.verdict = "fail"
            raise
        job.step_end("open", "pass", f"{sum(1 for _ in unpacked.rglob('*') if _.is_file())} part")

        # ---- mutating steps (snapshot → rollback on crash) ------------------------------
        self._mutating(job, unpacked, "accept_changes", self._do_accept)
        self._mutating(job, unpacked, "merge_runs", self._do_merge)
        self._mutating(job, unpacked, "format_a4", self._do_format)

        package.pack(unpacked, out)

        # ---- validate -------------------------------------------------------------------
        if job.is_enabled("validate"):
            job.step_start("validate")
            v = qa.make_validator(unpacked, src)
            notes = []
            if job.options("validate").get("auto_repair", True):
                n = v.repair()
                if n:
                    notes.append(f"Auto-repair {n} lỗi")
                    package.pack(unpacked, out)
                    v = qa.make_validator(unpacked, src)
            job.checks, job.parts, verdict = qa.run_validation(v, unpacked)
            bad = sum(c["status"] == "fail" for c in job.checks) + sum(p["status"] == "fail" for p in job.parts)
            warn = sum(p["status"] == "warn" for p in job.parts)
            job.verdict = verdict
            job.step_end("validate", verdict, f"{len(job.checks)} check, {len(job.parts)} part · {bad} FAIL · {warn} WARN"
                         + (" · " + "; ".join(notes) if notes else ""))
        else:
            job.verdict = "warn"
            job.add_log("Bước validate bị tắt - kết quả chưa được kiểm định.")
        job.set_output(out, out.name)

    # ------------------------------------------------------------------------------
    def _mutating(self, job, unpacked: Path, step_id: str, fn) -> None:
        if not job.is_enabled(step_id):
            return
        job.step_start(step_id)
        snap = job.workdir / f"snap_{step_id}"
        shutil.copytree(unpacked, snap)
        try:
            status, detail, log = fn(job, unpacked)
            job.step_end(step_id, status, detail, log)
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(unpacked, ignore_errors=True)
            shutil.copytree(snap, unpacked)
            job.step_end(step_id, "fail", f"{type(exc).__name__}: {exc} (đã rollback bước này)")
        finally:
            shutil.rmtree(snap, ignore_errors=True)

    @staticmethod
    def _do_accept(job, unpacked: Path):
        totals, log = acc.accept_all(unpacked)
        if not any(totals.values()):
            return "pass", "Không có tracked change nào", ""
        return "pass", ", ".join(f"{k}={v}" for k, v in totals.items() if v), "\n".join(log)

    @staticmethod
    def _do_merge(job, unpacked: Path):
        count, msg = skill_merge_runs(str(unpacked))
        if msg.startswith("Error"):
            raise RuntimeError(msg)
        return "pass", msg, ""

    @staticmethod
    def _do_format(job, unpacked: Path):
        o = job.options("format_a4")
        stats, log = formatter.format_document(
            unpacked, o.get("margins", "vn_admin"), o.get("fix_tables", True),
            o.get("fix_images", True), o.get("keep_orientation", True))
        detail = (f"{stats['sections']} section A4 · {stats['tables_fixed']}/{stats['tables_checked']} bảng đã co · "
                  f"{stats['images_fixed']} ảnh đã co")
        return ("warn" if stats["tables_fixed"] or stats["images_fixed"] else "pass"), detail, "\n".join(log)
