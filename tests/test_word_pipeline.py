import sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document  # noqa: E402
from docx.shared import Cm  # noqa: E402

from core.jobs import JobManager  # noqa: E402
from core.workspace import Workspace  # noqa: E402
from plugins import build_registry  # noqa: E402
from plugins.word_ops import accept_changes  # noqa: E402
from lxml import etree  # noqa: E402

W = accept_changes.W


def _make_docx(path: Path):
    d = Document()
    d.add_paragraph("Keep this ")
    t = d.add_table(rows=1, cols=2)
    for gc in t._tbl.tblGrid.findall(f"{{{W}}}gridCol"):
        gc.set(f"{{{W}}}w", "9000")                       # 18000 twips > A4 text width
    d.save(path)
    # inject tracked changes
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                s = data.decode()
                s = s.replace("Keep this </w:t></w:r>",
                    'Keep this </w:t></w:r>'
                    '<w:ins w:id="90" w:author="A" w:date="2024-01-01T00:00:00Z"><w:r><w:t>INSERTED</w:t></w:r></w:ins>'
                    '<w:del w:id="91" w:author="A" w:date="2024-01-01T00:00:00Z"><w:r><w:delText>DELETED</w:delText></w:r></w:del>', 1)
                data = s.encode()
            zout.writestr(item, data)
    tmp.replace(path)


def _run(tmp_path, steps):
    src = tmp_path / "in.docx"
    _make_docx(src)
    ws = Workspace(); jm = JobManager(ws, build_registry())
    job = jm.create("word", "upload", {"steps": steps})
    job.input_path, job.original_name = src, "in.docx"
    jm.run_sync(job)
    return job, ws


def test_pipeline_accept_merge_format(tmp_path):
    job, ws = _run(tmp_path, {"format_a4": {"enabled": True, "options": {"margins": "vn_admin"}}})
    assert job.status == "done", job.error
    assert job.verdict in ("pass", "warn")
    assert job.output_name == "in_QA_Verified.docx"
    with zipfile.ZipFile(job.output_path) as z:
        xml = z.read("word/document.xml").decode()
    assert "INSERTED" in xml and "DELETED" not in xml and "<w:ins " not in xml and "<w:del " not in xml
    assert 'w:w="11906"' in xml and 'w:left="1701"' in xml
    assert not any(n.endswith("/") for n in zipfile.ZipFile(job.output_path).namelist())
    fixed = [s for s in job.steps if s["id"] == "format_a4"][0]
    assert "1/1 bảng" in fixed["detail"]
    ws.cleanup_all()


def test_steps_can_be_skipped(tmp_path):
    job, ws = _run(tmp_path, {"accept_changes": {"enabled": False}, "format_a4": {"enabled": False}})
    assert job.status == "done"
    assert [s["status"] for s in job.steps if s["id"] == "accept_changes"] == ["skipped"]
    ws.cleanup_all()


def test_paragraph_mark_merge():
    xml = (f'<w:body xmlns:w="{W}"><w:p><w:pPr><w:rPr><w:del w:id="1" w:author="a"/></w:rPr></w:pPr><w:r><w:t>A</w:t></w:r></w:p>'
           f'<w:p><w:r><w:t>B</w:t></w:r></w:p></w:body>')
    root = etree.fromstring(xml)
    c = accept_changes.accept_tree(root)
    assert c["para_merged"] == 1
    assert "".join(root.itertext()) == "AB" and len(root.findall(f"{{{W}}}p")) == 1


def test_code_runner_blocks_dangerous(tmp_path):
    from core.script_runner import run_script
    assert not run_script("import subprocess", tmp_path / "a").ok
    r = run_script("from docx import Document\nopen('/etc/evil.txt','w')\n", tmp_path / "b")
    assert not r.ok
    r = run_script("from docx import Document\nd=Document(); d.add_paragraph('x'); d.save('/some/abs/path/out.docx')", tmp_path / "c")
    assert r.ok and r.docx_path.name == "out.docx"
    r = run_script("while True: pass", tmp_path / "d", timeout=3)
    assert not r.ok and "quá" in r.error
