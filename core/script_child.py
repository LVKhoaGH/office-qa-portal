"""Child-process entry for pasted python-docx code (`main.py --run-script script workdir`).

Guards (defence in depth, NOT a hardened sandbox - the code is pasted by the local user):
  * working dir = job temp dir; Document.save() is redirected into it
  * sys.addaudithook blocks process spawn, sockets, ctypes and file writes outside the job dir
"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import traceback
from pathlib import Path

BLOCKED_EVENTS = {
    "subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile",
    "socket.connect", "socket.bind", "socket.getaddrinfo", "socket.gethostbyname",
    "ctypes.dlopen", "ctypes.cdll.LoadLibrary", "webbrowser.open", "msvcrt.locking",
}
PATH_EVENTS = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "shutil.copyfile", "shutil.move",
               "shutil.rmtree", "os.truncate", "os.chmod", "os.symlink", "os.link"}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC


def _install_guards(workdir: Path) -> None:
    allowed = [os.path.normcase(str(workdir.resolve())), os.path.normcase(str(Path(tempfile.gettempdir()).resolve()))]

    def inside(p) -> bool:
        if isinstance(p, bytes):
            p = os.fsdecode(p)
        if not isinstance(p, str):
            return True
        full = os.path.normcase(os.path.abspath(p))
        return any(full == a or full.startswith(a + os.sep) for a in allowed)

    def hook(event: str, args) -> None:
        if event in BLOCKED_EVENTS or event.startswith("subprocess."):
            raise PermissionError(f"Sandbox: '{event}' bị chặn")
        if event == "open":
            path, mode, flags = args[0], args[1], args[2]
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                      (isinstance(flags, int) and flags & WRITE_FLAGS)
            if writing and not inside(path):
                raise PermissionError(f"Sandbox: không được ghi ra ngoài thư mục tạm: {path}")
        elif event in PATH_EVENTS:
            for a in args[:2]:
                if isinstance(a, (str, bytes)) and not inside(a):
                    raise PermissionError(f"Sandbox: '{event}' ngoài thư mục tạm: {a}")

    sys.addaudithook(hook)


def _patch_docx_save(workdir: Path) -> None:
    import docx.document as dd
    original = dd.Document.save

    def save(self, path_or_stream):
        if isinstance(path_or_stream, (str, os.PathLike)):
            name = os.path.basename(str(path_or_stream)) or "output.docx"
            if not name.lower().endswith(".docx"):
                name += ".docx"
            return original(self, str(workdir / name))
        original(self, str(workdir / "output_stream.docx"))     # BytesIO etc.
        return original(self, path_or_stream)

    dd.Document.save = save


def child_main(script_path: str, workdir: str) -> int:
    wd = Path(workdir).resolve()
    os.chdir(wd)
    sys.dont_write_bytecode = True
    code = Path(script_path).read_text(encoding="utf-8")
    out = open(wd / "_stdout.txt", "w", encoding="utf-8")
    err = open(wd / "_stderr.txt", "w", encoding="utf-8")
    rc = 0
    try:
        import docx  # noqa: F401   (preload before guards)
        import docx.shared, docx.enum.text, docx.enum.table, docx.enum.section, docx.oxml  # noqa: F401,E401
        _patch_docx_save(wd)
        _install_guards(wd)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            exec(compile(code, "<llm_script>", "exec"), {"__name__": "__main__", "__file__": script_path})
    except SystemExit as e:
        rc = 0 if e.code in (None, 0) else 1
    except BaseException:  # noqa: BLE001
        (wd / "_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        rc = 1
    finally:
        out.close(); err.close()
    return rc
