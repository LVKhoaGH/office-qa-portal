"""Start uvicorn on a free 127.0.0.1 port, open the browser, watch for idle shutdown."""
from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from . import APP_NAME, config
from .jobs import JobManager
from .paths import app_data_dir
from .server import AppContext, create_app
from .workspace import Workspace

log = logging.getLogger("oqa")


def _setup_logging() -> None:
    logging.basicConfig(filename=str(app_data_dir() / "app.log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", encoding="utf-8")


def _bind_socket(preferred: int) -> socket.socket:
    for port in ([preferred] if preferred else []) + [0]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", port))               # loopback only → no Windows Firewall prompt
            s.listen(64)
            return s
        except OSError:
            s.close()
    raise RuntimeError("Không mở được cổng localhost nào.")


def _existing_instance() -> str | None:
    f = app_data_dir() / "instance.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{data['port']}"
        with urllib.request.urlopen(url + "/api/health", timeout=1.5) as r:
            if json.loads(r.read()).get("app") == "office-qa-portal":
                return f"{url}/?t={data['token']}"
    except Exception:  # noqa: BLE001
        pass
    return None


def run_app() -> int:
    _setup_logging()
    url = _existing_instance()
    if url:                                            # single-instance: just reopen the browser
        webbrowser.open(url)
        return 0

    cfg = config.load()
    sock = _bind_socket(int(cfg.get("preferred_port") or 0))
    port = sock.getsockname()[1]
    token = secrets.token_urlsafe(24)

    from plugins import build_registry
    workspace = Workspace()
    registry = build_registry()
    jobs = JobManager(workspace, registry)

    server_holder: dict = {}
    ctx = AppContext(token=token, port=port, jobs=jobs, registry=registry,
                     shutdown=lambda: setattr(server_holder["server"], "should_exit", True))
    app = create_app(ctx)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, loop="asyncio",
                                           http="h11", ws="none", lifespan="off"))
    server_holder["server"] = server

    inst = app_data_dir() / "instance.json"
    inst.write_text(json.dumps({"port": port, "token": token, "pid": os.getpid()}), encoding="utf-8")
    url = f"http://127.0.0.1:{port}/?t={token}"

    def opener() -> None:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        if not os.environ.get("OQA_NO_BROWSER"):
            webbrowser.open(url)
        log.info("%s running at http://127.0.0.1:%s", APP_NAME, port)

    def watchdog() -> None:
        idle = float(cfg.get("idle_shutdown_minutes") or 0) * 60
        t0 = time.time()
        while not server.should_exit and idle:
            time.sleep(5)
            ref = ctx.last_ping if ctx.seen_ping else t0
            if time.time() - ref > (idle if ctx.seen_ping else max(idle, 600)):
                log.info("Idle timeout → shutdown")
                server.should_exit = True

    threading.Thread(target=opener, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        jobs.shutdown()
        workspace.cleanup_all()
        try:
            inst.unlink()
        except OSError:
            pass
    return 0
