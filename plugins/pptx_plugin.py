"""PowerPoint plugin - 'Ready to Plug' skeleton (phase 3).

To finish: vendor clean.py + thumbnail.py from the pptx skill; validators.PPTXSchemaValidator
is already vendored. thumbnail needs soffice (PDF) + pdftoppm (Poppler).
"""
from __future__ import annotations

from .base import OfficePlugin, PluginError, StepDef


class PowerPointPlugin(OfficePlugin):
    id = "pptx"
    name = "PowerPoint Visual QA"
    icon = "🖼️"
    extensions = (".pptx",)
    status = "ready_to_plug"
    description = "Dọn orphan parts (clean.py), validate XSD và tạo thumbnail grid (thumbnail.py). Cần LibreOffice + Poppler."

    def steps(self) -> list[StepDef]:
        return [
            StepDef("clean", "Clean orphan files (clean.py)"),
            StepDef("validate", "Kiểm tra OOXML + chart/slide checks (XSD)"),
            StepDef("thumbnail", "Render thumbnail (soffice + pdftoppm)", requires_tools=["soffice", "pdftoppm"]),
        ]

    def run(self, job) -> None:
        raise PluginError("Module PowerPoint chưa được cắm (Ready to Plug) - dự kiến giai đoạn 3.")
