"""Expose the vendored Anthropic `docx` skill scripts as importable modules.

Layout mirrors the original skill:
    vendor/skill_scripts/merge_runs.py      (imports `office.helpers`)
    vendor/skill_scripts/office/helpers     (imported as `helpers` by validators)
    vendor/skill_scripts/office/validators
"""
import sys
from pathlib import Path


def _setup() -> None:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for rel in ("vendor/skill_scripts", "vendor/skill_scripts/office"):
        p = str(root / rel)
        if p not in sys.path:
            sys.path.insert(0, p)


_setup()
