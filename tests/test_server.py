import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from docx import Document

from core.jobs import JobManager
from core.server import AppContext, create_app
from core.workspace import Workspace
from plugins import build_registry


def _client():
    ws, reg = Workspace(), build_registry()
    ctx = AppContext(token="tok", port=9999, jobs=JobManager(ws, reg), registry=reg, shutdown=lambda: None)
    return TestClient(create_app(ctx), base_url="http://127.0.0.1:9999"), ws


def test_auth_and_upload_flow(tmp_path):
    c, ws = _client()
    assert c.get("/api/plugins").status_code == 401
    assert c.get("/?t=tok", follow_redirects=False).status_code == 302          # sets cookie
    assert c.get("/").status_code == 200
    assert len(c.get("/api/plugins").json()["plugins"]) == 3
    bad = TestClient(c.app, base_url="http://evil.com")
    assert bad.get("/api/health").status_code == 400                             # host guard

    p = tmp_path / "t.docx"; d = Document(); d.add_paragraph("hi"); d.save(p)
    r = c.post("/api/jobs", data={"plugin": "word", "mode": "upload", "config": "{}"},
               files={"file": ("t.docx", p.read_bytes())})
    jid = r.json()["job_id"]
    for _ in range(100):
        snap = c.get(f"/api/jobs/{jid}").json()
        if snap["status"] in ("done", "error"):
            break
        time.sleep(0.2)
    assert snap["status"] == "done", snap
    dl = c.get(f"/api/jobs/{jid}/download")
    assert dl.status_code == 200 and dl.content[:2] == b"PK"
    assert c.post("/api/jobs", data={"plugin": "excel", "mode": "upload"}, files={"file": ("a.xlsx", b"x")}).status_code == 409
    ws.cleanup_all()


def test_bad_upload_rejected(tmp_path):
    c, ws = _client(); c.get("/?t=tok")
    r = c.post("/api/jobs", data={"plugin": "word", "mode": "upload"}, files={"file": ("x.docx", b"not a zip")})
    jid = r.json()["job_id"]
    for _ in range(50):
        s = c.get(f"/api/jobs/{jid}").json()
        if s["status"] != "queued" and s["status"] != "running":
            break
        time.sleep(0.1)
    assert s["status"] == "error" and "ZIP" in s["error"]
    ws.cleanup_all()
