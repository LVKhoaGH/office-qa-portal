"""Run LLM-generated python-docx code in a separate, time-boxed, guarded process.

The child is the same interpreter (in the .exe: `OfficeQAPortal.exe --run-script <file> <workdir>`),
so it uses the python-docx bundled in the exe. See core/script_child.py for the guards.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .paths import is_frozen, project_root

MAX_CODE_BYTES = 300_000
TIMEOUT_SECONDS = 60
BLOCKED_IMPORTS = {
    "subprocess", "socket", "ctypes", "urllib", "http", "requests", "ftplib", "smtplib", "telnetlib",
    "webbrowser", "multiprocessing", "pty", "winreg", "msvcrt", "asyncio", "paramiko", "pip", "importlib",
}
BLOCKED_CALLS = {"eval", "exec", "__import__", "compile"}


@dataclass
class ScriptResult:
    ok: bool
    docx_path: Path | None = None
    stdout: str = ""
    stderr: str = ""
    error: str = ""


def static_check(code: str) -> str | None:
    if len(code.encode("utf-8", "ignore")) > MAX_CODE_BYTES:
        return "Mã quá dài (> 300 KB)."
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"Lỗi cú pháp Python dòng {exc.lineno}: {exc.msg}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in BLOCKED_IMPORTS:
                    return f"Không cho phép import '{a.name}' (dòng {node.lineno}) trong sandbox."
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in BLOCKED_IMPORTS:
                return f"Không cho phép import từ '{node.module}' (dòng {node.lineno}) trong sandbox."
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
            return f"Không cho phép gọi {node.func.id}() (dòng {node.lineno}) trong sandbox."
    return None


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=0x08000000)
    proc.kill()


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return ""


def run_script(code: str, workdir: Path, timeout: int = TIMEOUT_SECONDS) -> ScriptResult:
    err = static_check(code)
    if err:
        return ScriptResult(False, error=err)
    workdir.mkdir(parents=True, exist_ok=True)
    script = workdir / "_script.py"
    script.write_text(code, encoding="utf-8")

    if is_frozen():
        cmd = [sys.executable, "--run-script", str(script), str(workdir)]
    else:
        cmd = [sys.executable, str(project_root() / "main.py"), "--run-script", str(script), str(workdir)]
    env = os.environ.copy()
    env.update(PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    flags = 0x08000000 if os.name == "nt" else 0       # CREATE_NO_WINDOW
    proc = subprocess.Popen(cmd, cwd=str(workdir), env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags)
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        return ScriptResult(False, stdout=_read(workdir / "_stdout.txt"), stderr=_read(workdir / "_stderr.txt"),
                            error=f"Script chạy quá {timeout}s - đã dừng (nghi vòng lặp vô hạn).")
    stdout, stderr = _read(workdir / "_stdout.txt"), _read(workdir / "_stderr.txt")
    if rc != 0:
        tb = _read(workdir / "_error.txt").strip().splitlines()
        return ScriptResult(False, stdout=stdout, stderr=stderr,
                            error="Script lỗi: " + (tb[-1] if tb else f"exit code {rc}") + "\n" + "\n".join(tb[-12:]))
    outs = [p for p in workdir.glob("*.docx")]
    if not outs:
        return ScriptResult(False, stdout=stdout, stderr=stderr,
                            error="Script chạy xong nhưng không tạo file .docx - hãy chắc chắn có doc.save('ten_file.docx').")
    newest = max(outs, key=lambda p: p.stat().st_mtime)
    return ScriptResult(True, newest, stdout, stderr)
