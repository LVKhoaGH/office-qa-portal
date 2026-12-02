# -*- mode: python ; coding: utf-8 -*-
# Build: pyinstaller OfficeQAPortal.spec --noconfirm --clean
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hidden = [
    # web stack
    "uvicorn", "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.asyncio", "uvicorn.protocols",
    "uvicorn.protocols.http", "uvicorn.protocols.http.h11_impl", "uvicorn.lifespan", "uvicorn.lifespan.off",
    "h11", "anyio", "anyio._backends._asyncio", "multipart", "python_multipart",
    # office / xml
    "docx", "lxml", "lxml.etree", "lxml._elementpath", "defusedxml", "defusedxml.ElementTree",
    "defusedxml.minidom", "defusedxml.common", "xml.dom.minidom", "xml.parsers.expat",
    # vendored Anthropic docx-skill scripts (added to sys.path at runtime by core/vendor_path.py)
    "merge_runs", "accept_changes", "office", "office.soffice", "helpers", "helpers.pptx_chart",
    "helpers.pptx_slide", "helpers.pptx_theme", "validators", "validators.base", "validators.docx",
    "validators.pptx", "validators.redlining",
]
for pkg in ("fastapi", "starlette", "docx", "core", "plugins"):
    hidden += collect_submodules(pkg)

datas = [("static", "static"), ("schemas", "schemas"), ("tools/README.txt", "tools_readme")]
datas += collect_data_files("docx")                    # python-docx default.docx template

a = Analysis(
    ["main.py"],
    pathex=[".", "vendor/skill_scripts", "vendor/skill_scripts/office"],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "PIL.ImageTk"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="OfficeQAPortal",
    console=False,          # windowed: no black console; logs -> %LOCALAPPDATA%\OfficeQAPortal\app.log
    upx=False,              # UPX raises AV false-positives
    runtime_tmpdir=None,
)
