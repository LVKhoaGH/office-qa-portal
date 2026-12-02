"""FastAPI app: local-only API + static UI."""
from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import APP_NAME, APP_VERSION, external_tools
from .jobs import JobManager
from .paths import get_resource_path
from .script_runner import MAX_CODE_BYTES

MAX_UPLOAD = 100 * 1024 * 1024
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@dataclass
class AppContext:
    token: str
    port: int
    jobs: JobManager
    registry: object
    shutdown: Callable[[], None]
    last_ping: float = field(default_factory=time.time)
    seen_ping: bool = False

    @property
    def allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}


def create_app(ctx: AppContext) -> FastAPI:
    app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url=None, redoc_url=None, openapi_url=None)
    static_dir = get_resource_path("static")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host", "") not in ctx.allowed_hosts:          # DNS-rebinding guard
            return JSONResponse({"detail": "Host không hợp lệ"}, status_code=400)
        path = request.url.path
        if path.startswith("/api/") and path != "/api/health":
            cookie = request.cookies.get("oqa_token", "")
            if not secrets.compare_digest(cookie, ctx.token):
                return JSONResponse({"detail": "Chưa xác thực - hãy mở app từ file .exe"}, status_code=401)
            origin = request.headers.get("origin")
            if request.method != "GET" and origin and origin.replace("http://", "") not in ctx.allowed_hosts:
                return JSONResponse({"detail": "Origin không hợp lệ"}, status_code=403)
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    @app.get("/", include_in_schema=False)
    async def index(request: Request, t: str | None = None):
        if t is not None:
            if not secrets.compare_digest(t, ctx.token):
                return HTMLResponse("<h3>Token sai.</h3>", status_code=403)
            r = RedirectResponse("/", status_code=302)
            r.set_cookie("oqa_token", ctx.token, httponly=True, samesite="strict")
            return r
        if not secrets.compare_digest(request.cookies.get("oqa_token", ""), ctx.token):
            return HTMLResponse("<h3>Hãy mở ứng dụng bằng cách double-click OfficeQAPortal.exe.</h3>", status_code=403)
        return FileResponse(static_dir / "index.html")

    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    # ---------------------------------------------------------------- meta
    @app.get("/api/health")
    async def health():
        return {"app": "office-qa-portal", "version": APP_VERSION}

    @app.get("/api/ping")
    async def ping():
        ctx.last_ping, ctx.seen_ping = time.time(), True
        return {"ok": True}

    @app.post("/api/shutdown")
    async def shutdown():
        threading.Timer(0.4, ctx.shutdown).start()
        return {"ok": True}

    @app.get("/api/plugins")
    async def plugins():
        return {"version": APP_VERSION, "plugins": [p.describe() for p in ctx.registry.all()]}

    # ---------------------------------------------------------------- jobs
    @app.post("/api/jobs")
    async def create_job(plugin: str = Form(...), mode: str = Form("upload"), config: str = Form("{}"),
                         code: str = Form(""), file: UploadFile | None = File(None)):
        try:
            plug = ctx.registry.get(plugin)
            cfg = json.loads(config or "{}")
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc))
        if plug.status != "ready":
            raise HTTPException(409, f"Module '{plug.name}' chưa sẵn sàng (Ready to Plug).")
        if mode not in plug.input_modes:
            raise HTTPException(400, "Chế độ đầu vào không được hỗ trợ.")
        job = ctx.jobs.create(plugin, mode, cfg)
        if mode == "upload":
            if file is None or not file.filename:
                ctx.jobs.delete(job.id); raise HTTPException(400, "Chưa chọn file.")
            ext = Path(file.filename).suffix.lower()
            if ext not in plug.extensions:
                ctx.jobs.delete(job.id); raise HTTPException(400, f"Chỉ nhận {', '.join(plug.extensions)}")
            dest = job.workdir / "input" / "source.docx"
            dest.parent.mkdir(parents=True, exist_ok=True)
            size = 0
            with open(dest, "wb") as f:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        f.close(); ctx.jobs.delete(job.id); raise HTTPException(413, "File vượt 100 MB.")
                    f.write(chunk)
            job.input_path, job.original_name = dest, Path(file.filename).name
        else:
            if not code.strip():
                ctx.jobs.delete(job.id); raise HTTPException(400, "Chưa dán mã Python.")
            if len(code.encode()) > MAX_CODE_BYTES:
                ctx.jobs.delete(job.id); raise HTTPException(413, "Mã quá dài.")
            job.code = code
        ctx.jobs.submit(job)
        return {"job_id": job.id}

    @app.get("/api/jobs/{job_id}")
    async def job_state(job_id: str):
        job = ctx.jobs.get(job_id)
        if not job:
            raise HTTPException(404, "Job không tồn tại")
        return job.snapshot()

    @app.get("/api/jobs/{job_id}/download")
    async def job_download(job_id: str):
        job = ctx.jobs.get(job_id)
        if not job or not job.output_path or not job.output_path.exists():
            raise HTTPException(404, "Chưa có file kết quả")
        return FileResponse(job.output_path, filename=job.output_name, media_type=DOCX_MIME)

    @app.delete("/api/jobs/{job_id}")
    async def job_delete(job_id: str):
        ctx.jobs.delete(job_id)
        return {"ok": True}

    # ---------------------------------------------------------------- external tools
    @app.get("/api/tools")
    async def tools():
        return {"tools": external_tools.detect_all()}

    @app.post("/api/tools/{tool_id}/path")
    async def tool_path(tool_id: str, request: Request):
        body = await request.json()
        try:
            return external_tools.set_manual_path(tool_id, body.get("path", ""))
        except (ValueError, KeyError) as exc:
            raise HTTPException(400, str(exc))

    @app.delete("/api/tools/{tool_id}/path")
    async def tool_path_clear(tool_id: str):
        try:
            return external_tools.clear_manual_path(tool_id)
        except KeyError:
            raise HTTPException(404, "Tool không tồn tại")

    @app.post("/api/tools/{tool_id}/install")
    async def tool_install(tool_id: str):
        try:
            return external_tools.start_install(tool_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    return app
