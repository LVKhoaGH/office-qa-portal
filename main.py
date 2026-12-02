"""Office QA & Formatter Portal - entry point (also the PyInstaller entry)."""
from __future__ import annotations

import multiprocessing
import os
import sys


def _fix_std_streams() -> None:
    # PyInstaller --noconsole: sys.stdout/stderr are None
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))


def main() -> int:
    multiprocessing.freeze_support()
    _fix_std_streams()

    if len(sys.argv) >= 4 and sys.argv[1] == "--run-script":          # code-runner child
        from core.script_child import child_main
        return child_main(sys.argv[2], sys.argv[3])
    if "--selftest" in sys.argv:
        from core.selftest import run_selftest
        return run_selftest()

    from core.launcher import run_app
    return run_app()


if __name__ == "__main__":
    sys.exit(main())
