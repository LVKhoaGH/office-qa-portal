"""Detect / configure / portable-install external tools (LibreOffice, Poppler) without admin rights.

Search order: config.json manual path -> ./tools next to the .exe -> %LOCALAPPDATA%\\OfficeQAPortal\\tools -> PATH
-> (read-only) default install dirs. The Word module does NOT need any of these.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import core  # noqa: F401
from helpers import safe_extract  # type: ignore

from . import config
from .paths import app_data_dir, exe_dir

_EXT = ".exe" if os.name == "nt" else ""


@dataclass(frozen=True)
class ToolSpec:
    id: str
    label: str
    exe: str
    used_by: str
    default_dirs: tuple[str, ...] = ()


TOOLS: dict[str, ToolSpec] = {
    "soffice": ToolSpec("soffice", "LibreOffice (soffice)", "soffice" + _EXT, "Excel recalc, PowerPoint thumbnail",
                        (r"C:\Program Files\LibreOffice\program", r"C:\Program Files (x86)\LibreOffice\program")),
    "pdftoppm": ToolSpec("pdftoppm", "Poppler (pdftoppm)", "pdftoppm" + _EXT, "PowerPoint thumbnail (PDF → ảnh)",
                         (r"C:\Program Files\poppler\Library\bin", r"C:\poppler\Library\bin")),
}


def _find_in(root: Path, exe: str, depth: int = 6) -> Path | None:
    if not root.is_dir():
        return None
    base = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        if len(Path(dirpath).parts) - base >= depth:
            dirnames[:] = []
        if exe in filenames:
            return Path(dirpath) / exe
    return None


def _locate(tool_id: str) -> tuple[Path | None, str]:
    spec = TOOLS[tool_id]
    manual = config.load().get("tool_paths", {}).get(tool_id)
    if manual and Path(manual).is_file():
        return Path(manual), "manual"
    for label, root in (("./tools", exe_dir() / "tools"), ("appdata", app_data_dir() / "tools")):
        hit = _find_in(root, spec.exe)
        if hit:
            return hit, label
    which = shutil.which(spec.exe)
    if which:
        return Path(which), "PATH"
    for d in spec.default_dirs:
        p = Path(d) / spec.exe
        if p.is_file():
            return p, "default-install"
    return None, ""


def resolve(tool_id: str) -> Path | None:
    """Used by plugins: path of the tool or None."""
    return _locate(tool_id)[0]


def detect(tool_id: str) -> dict:
    spec = TOOLS[tool_id]
    path, source = _locate(tool_id)
    return {"id": tool_id, "label": spec.label, "used_by": spec.used_by, "found": bool(path),
            "path": str(path) if path else "", "source": source,
            "manual_path": config.load().get("tool_paths", {}).get(tool_id, ""),
            "install": install_status(tool_id)}


def detect_all() -> list[dict]:
    return [detect(t) for t in TOOLS]


def set_manual_path(tool_id: str, path: str) -> dict:
    spec = TOOLS[tool_id]
    p = Path(path.strip().strip('"'))
    if p.is_dir():
        p = _find_in(p, spec.exe) or p / spec.exe
    if not p.is_file() or p.name.lower() != spec.exe.lower():
        raise ValueError(f"Không tìm thấy {spec.exe} tại: {path}")
    cfg = config.load()
    cfg.setdefault("tool_paths", {})[tool_id] = str(p)
    config.save(cfg)
    return detect(tool_id)


def clear_manual_path(tool_id: str) -> dict:
    cfg = config.load()
    cfg.get("tool_paths", {}).pop(tool_id, None)
    config.save(cfg)
    return detect(tool_id)


# ----------------------------------------------------------------------------- portable install
_STATE: dict[str, dict] = {}
_LOCK = threading.Lock()


def install_status(tool_id: str) -> dict:
    with _LOCK:
        return dict(_STATE.get(tool_id, {"state": "idle", "percent": 0, "message": ""}))


def _set(tool_id: str, **kw) -> None:
    with _LOCK:
        _STATE.setdefault(tool_id, {"state": "idle", "percent": 0, "message": ""}).update(kw)


def _download(tool_id: str, url: str, dest: Path) -> None:
    if not url.lower().startswith("https://"):
        raise ValueError("Chỉ cho phép tải qua HTTPS.")
    req = urllib.request.Request(url, headers={"User-Agent": "OfficeQAPortal/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:   # honours system/env proxy
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(256 * 1024):
            f.write(chunk)
            done += len(chunk)
            if total:
                _set(tool_id, percent=int(done * 100 / total), message=f"Đang tải {done // 1048576}/{total // 1048576} MB")


def _install_worker(tool_id: str) -> None:
    cfg = config.load()
    root = app_data_dir() / "tools"
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f"_dl_{tool_id}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        _set(tool_id, state="downloading", percent=0, message="Bắt đầu tải...")
        if tool_id == "pdftoppm":
            archive = tmp / "poppler.zip"
            _download(tool_id, cfg["poppler_zip_url"], archive)
            _set(tool_id, state="extracting", percent=100, message="Đang giải nén Poppler...")
            target = root / "poppler"
            shutil.rmtree(target, ignore_errors=True)
            with zipfile.ZipFile(archive) as zf:
                safe_extract(zf, target)
        elif tool_id == "soffice":
            msi = tmp / "libreoffice.msi"
            _download(tool_id, cfg["libreoffice_msi_url"], msi)
            if os.name != "nt":
                raise RuntimeError("Cài LibreOffice portable chỉ hỗ trợ Windows.")
            _set(tool_id, state="installing", percent=100,
                 message="Đang trích xuất MSI (msiexec /a, không cần Admin) - có thể mất vài phút...")
            target = root / "libreoffice"
            shutil.rmtree(target, ignore_errors=True)
            r = subprocess.run(["msiexec", "/a", str(msi), "/qn", f"TARGETDIR={target}"],
                               capture_output=True, timeout=1200, creationflags=0x08000000)
            if r.returncode != 0:
                raise RuntimeError(f"msiexec thất bại (mã {r.returncode}) - chính sách domain có thể chặn. "
                                   f"Hãy đặt LibreOffice portable vào thư mục ./tools hoặc chọn đường dẫn thủ công.")
        found = resolve(tool_id)
        if not found:
            raise RuntimeError("Đã tải xong nhưng không tìm thấy file thực thi trong gói.")
        _set(tool_id, state="done", percent=100, message=f"Sẵn sàng: {found}")
    except Exception as exc:  # noqa: BLE001
        _set(tool_id, state="error", message=f"{type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def start_install(tool_id: str) -> dict:
    if tool_id not in TOOLS:
        raise ValueError("Tool không hợp lệ")
    if install_status(tool_id)["state"] in ("downloading", "extracting", "installing"):
        return install_status(tool_id)
    _set(tool_id, state="downloading", percent=0, message="Khởi động...")
    threading.Thread(target=_install_worker, args=(tool_id,), daemon=True, name=f"install-{tool_id}").start()
    return install_status(tool_id)
