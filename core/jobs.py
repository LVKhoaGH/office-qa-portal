"""Job model + runner. A Job doubles as the context object handed to plugins."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .workspace import Workspace

STEP_STATUSES = ("pending", "running", "pass", "warn", "fail", "skipped")


class Job:
    def __init__(self, plugin_id: str, mode: str, workdir: Path, config: dict[str, Any]):
        self.id = uuid.uuid4().hex[:12]
        self.plugin_id = plugin_id
        self.mode = mode                      # "upload" | "code"
        self.workdir = workdir
        self.config = config
        self.input_path: Path | None = None
        self.original_name = ""
        self.code = ""
        self.status = "queued"                # queued|running|done|error
        self.verdict = ""                     # pass|warn|fail (final QA verdict)
        self.error = ""
        self.steps: list[dict[str, Any]] = []
        self.checks: list[dict[str, str]] = []
        self.parts: list[dict[str, str]] = []
        self.log: list[str] = []
        self.output_path: Path | None = None
        self.output_name = ""
        self.created = time.time()
        self.finished = 0.0
        self._lock = threading.RLock()

    # ---- helpers used by plugins -------------------------------------------------
    def init_steps(self, steps: list[dict[str, Any]]) -> None:
        with self._lock:
            self.steps = [
                {"id": s["id"], "label": s["label"],
                 "status": "pending" if s.get("enabled", True) else "skipped",
                 "detail": "Bỏ qua (không tích chọn)" if not s.get("enabled", True) else "",
                 "log": "", "seconds": 0.0}
                for s in steps
            ]

    def _step(self, step_id: str) -> dict[str, Any]:
        for s in self.steps:
            if s["id"] == step_id:
                return s
        raise KeyError(step_id)

    def step_start(self, step_id: str) -> None:
        with self._lock:
            s = self._step(step_id)
            s["status"] = "running"
            s["_t0"] = time.time()

    def step_end(self, step_id: str, status: str, detail: str = "", log: str = "") -> None:
        assert status in STEP_STATUSES
        with self._lock:
            s = self._step(step_id)
            s["seconds"] = round(time.time() - s.pop("_t0", time.time()), 2)
            s["status"], s["detail"], s["log"] = status, detail, log

    def add_log(self, text: str) -> None:
        with self._lock:
            self.log.append(text)

    def set_output(self, path: Path, name: str) -> None:
        with self._lock:
            self.output_path, self.output_name = path, name

    def is_enabled(self, step_id: str) -> bool:
        return bool(self.config.get("steps", {}).get(step_id, {}).get("enabled", True))

    def options(self, step_id: str) -> dict[str, Any]:
        return self.config.get("steps", {}).get(step_id, {}).get("options", {}) or {}

    # ---- serialisation ------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "id": self.id, "plugin": self.plugin_id, "mode": self.mode,
                "status": self.status, "verdict": self.verdict, "error": self.error,
                "input_name": self.original_name,
                "steps": [{k: v for k, v in s.items() if not k.startswith("_")} for s in self.steps],
                "checks": list(self.checks), "parts": list(self.parts),
                "log": "\n".join(self.log),
                "output_name": self.output_name,
                "can_download": bool(self.output_path and self.output_path.exists()),
            }


class JobManager:
    def __init__(self, workspace: Workspace, registry) -> None:
        self.workspace = workspace
        self.registry = registry
        self.jobs: dict[str, Job] = {}
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="oqa-job")
        self._lock = threading.Lock()

    def create(self, plugin_id: str, mode: str, config: dict[str, Any]) -> Job:
        self.workspace.cleanup_old()
        tmp_id = uuid.uuid4().hex[:12]
        workdir = self.workspace.new_job_dir(tmp_id)
        job = Job(plugin_id, mode, workdir, config)
        # keep folder name == job id
        new_dir = self.workspace.root / job.id
        workdir.rename(new_dir)
        job.workdir = new_dir
        with self._lock:
            self.jobs[job.id] = job
        return job

    def submit(self, job: Job) -> None:
        self._pool.submit(self._run, job)

    def _run(self, job: Job) -> None:
        job.status = "running"
        try:
            plugin = self.registry.get(job.plugin_id)
            plugin.run(job)
            job.status = "done"
        except Exception as exc:  # noqa: BLE001
            job.status = "error"
            job.error = f"{type(exc).__name__}: {exc}"
            job.add_log(traceback.format_exc())
            job.verdict = job.verdict or "fail"
        finally:
            job.finished = time.time()

    def run_sync(self, job: Job) -> None:
        self._run(job)

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def delete(self, job_id: str) -> None:
        with self._lock:
            self.jobs.pop(job_id, None)
        self.workspace.remove(job_id)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
