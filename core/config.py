"""Persistent user config in %LOCALAPPDATA%\\OfficeQAPortal\\config.json."""
from __future__ import annotations

import json
import threading
from typing import Any

from .paths import app_data_dir

_LOCK = threading.Lock()

DEFAULTS: dict[str, Any] = {
    "tool_paths": {},                 # {"soffice": "C:\\...\\soffice.exe", "pdftoppm": "..."}
    "preferred_port": 8765,           # 0 = always random
    "idle_shutdown_minutes": 10,      # auto-exit when the browser tab is closed
    "poppler_zip_url": "https://github.com/oschwartz10612/poppler-windows/releases/download/v24.08.0-0/Release-24.08.0-0.zip",
    "libreoffice_msi_url": "https://downloadarchive.documentfoundation.org/libreoffice/old/24.8.7.2/win/x86_64/LibreOffice_24.8.7.2_Win_x64.msi",
}


def _path():
    return app_data_dir() / "config.json"


def load() -> dict[str, Any]:
    with _LOCK:
        cfg = json.loads(json.dumps(DEFAULTS))
        try:
            data = json.loads(_path().read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    cfg[k] = v
        except (OSError, ValueError):
            pass
        return cfg


def save(cfg: dict[str, Any]) -> None:
    with _LOCK:
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_path())


def update(**changes: Any) -> dict[str, Any]:
    cfg = load()
    cfg.update(changes)
    save(cfg)
    return cfg
