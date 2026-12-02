"""Excel plugin - 'Ready to Plug' skeleton (phase 2).

To finish: vendor recalc.py from the xlsx skill, implement run() to
(1) recalc with LibreOffice (core.external_tools.resolve('soffice')),
(2) scan every cell for #REF!/#DIV/0!/#VALUE!/#N/A/#NAME?, (3) report to the job.
"""
from __future__ import annotations

from .base import OfficePlugin, PluginError, StepDef


class ExcelPlugin(OfficePlugin):
    id = "excel"
    name = "Excel Audit"
    icon = "📊"
    extensions = (".xlsx", ".xlsm")
    status = "ready_to_plug"
    description = "Recalculate formulas (recalc.py) và quét lỗi #REF!, #DIV/0!, #VALUE!... Cần LibreOffice."

    def steps(self) -> list[StepDef]:
        return [
            StepDef("recalc", "Recalculate bằng LibreOffice (recalc.py)", requires_tools=["soffice"]),
            StepDef("scan_errors", "Quét lỗi công thức toàn workbook"),
            StepDef("validate", "Kiểm tra cấu trúc OOXML (XSD)"),
        ]

    def run(self, job) -> None:
        raise PluginError("Module Excel chưa được cắm (Ready to Plug) - dự kiến giai đoạn 2.")
