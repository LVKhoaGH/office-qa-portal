"""Temporary workspace manager - one folder per job, all removed on exit."""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path


class Workspace:
    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="oqa_"))

    def new_job_dir(self, job_id: str) -> Path:
        d = self.root / job_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def remove(self, job_id: str) -> None:
        shutil.rmtree(self.root / job_id, ignore_errors=True)

    def cleanup_old(self, max_age_seconds: int = 7200) -> list[str]:
        removed = []
        now = time.time()
        for d in self.root.iterdir():
            try:
                if d.is_dir() and now - d.stat().st_mtime > max_age_seconds:
                    shutil.rmtree(d, ignore_errors=True)
                    removed.append(d.name)
            except OSError:
                pass
        return removed

    def cleanup_all(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
