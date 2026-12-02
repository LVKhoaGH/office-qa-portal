"""Path helpers that work both in dev and inside a PyInstaller --onefile bundle."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled data (schemas/, static/, ...). Uses sys._MEIPASS when frozen."""
    base = Path(getattr(sys, "_MEIPASS", project_root()))
    return base / relative_path


def exe_dir() -> Path:
    """Directory that contains the .exe (or the project root in dev)."""
    return Path(sys.executable).resolve().parent if is_frozen() else project_root()


def app_data_dir() -> Path:
    """%LOCALAPPDATA%\\OfficeQAPortal (writable for Standard Users)."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    p = root / "OfficeQAPortal"
    p.mkdir(parents=True, exist_ok=True)
    return p
