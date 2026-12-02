"""Safe open / pack of .docx packages."""
from __future__ import annotations

import zipfile
from pathlib import Path

import core  # noqa: F401  (vendor path)
from helpers import rezip, safe_extract  # type: ignore

from ..base import PluginError

MAX_ENTRIES = 10_000
MAX_UNCOMPRESSED = 800 * 1024 * 1024


def check_docx(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise PluginError("File không phải gói .docx hợp lệ (không phải ZIP). Có thể file bị hỏng hoặc là .doc cũ.")
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        names = {i.filename for i in infos}
        if len(infos) > MAX_ENTRIES:
            raise PluginError("Gói .docx có quá nhiều thành phần - từ chối vì lý do an toàn.")
        if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
            raise PluginError("Dung lượng giải nén quá lớn (nghi ZIP bomb) - từ chối.")
        if "[Content_Types].xml" not in names or "word/document.xml" not in names:
            raise PluginError("Thiếu [Content_Types].xml hoặc word/document.xml - không phải file Word hợp lệ.")


def unpack(path: Path, dest: Path) -> None:
    check_docx(path)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as zf:
        safe_extract(zf, dest)


def pack(src_dir: Path, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rezip(src_dir, out_path)
