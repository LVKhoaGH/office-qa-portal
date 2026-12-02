"""Pure-Python 'Accept all tracked changes' (no LibreOffice needed).

Equivalent in effect to the skill's accept_changes.py (LibreOffice macro), implemented on the
unpacked OOXML with lxml, for: document.xml, header*/footer*, footnotes, endnotes.
"""
from __future__ import annotations

from pathlib import Path

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def q(tag: str) -> str:
    return f"{{{W}}}{tag}"


PROP_CHANGE_TAGS = {q(t) for t in (
    "rPrChange", "pPrChange", "sectPrChange", "tblPrChange", "tcPrChange", "trPrChange",
    "tblGridChange", "tblPrExChange", "numberingChange")}
RANGE_TAGS = {q(t) for t in (
    "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd",
    "customXmlInsRangeStart", "customXmlInsRangeEnd", "customXmlDelRangeStart", "customXmlDelRangeEnd",
    "customXmlMoveFromRangeStart", "customXmlMoveFromRangeEnd",
    "customXmlMoveToRangeStart", "customXmlMoveToRangeEnd")}
MARKER_PARENTS = {q("rPr"), q("trPr"), q("numPr"), q("tcPr"), f"{{{M}}}ctrlPr"}

PARTS_GLOBS = ("word/document.xml", "word/header*.xml", "word/footer*.xml",
               "word/footnotes.xml", "word/endnotes.xml")


def _parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def _unwrap(el: etree._Element) -> None:
    parent = el.getparent()
    idx = parent.index(el)
    for child in list(el):
        parent.insert(idx, child)
        idx += 1
    parent.remove(el)


def accept_tree(root: etree._Element) -> dict[str, int]:
    c = dict(ins=0, deleted=0, para_merged=0, rows_removed=0, prop_changes=0)

    # 1) paragraph-mark markers
    flagged: list[etree._Element] = []
    for p in list(root.iter(q("p"))):
        ppr = p.find(q("pPr"))
        rpr = ppr.find(q("rPr")) if ppr is not None else None
        if rpr is None:
            continue
        is_deleted = rpr.find(q("del")) is not None or rpr.find(q("moveFrom")) is not None
        for tag in ("ins", "del", "moveFrom", "moveTo"):
            for m in rpr.findall(q(tag)):
                rpr.remove(m)
        if is_deleted:
            flagged.append(p)

    # 2) table rows
    for tr in list(root.iter(q("tr"))):
        trpr = tr.find(q("trPr"))
        if trpr is None:
            continue
        if trpr.find(q("del")) is not None:
            tr.getparent().remove(tr)
            c["rows_removed"] += 1
            continue
        for m in trpr.findall(q("ins")):
            trpr.remove(m)
    for tag in ("cellIns", "cellDel", "cellMerge"):
        for el in list(root.iter(q(tag))):
            el.getparent().remove(el)
    for el in list(root.iter(q("ins"))):          # <w:numPr><w:ins/></w:numPr>
        if el.getparent() is not None and el.getparent().tag == q("numPr"):
            el.getparent().remove(el)

    # 3) run-level deletions / moved-from
    for tag in ("del", "moveFrom"):
        for el in list(root.iter(q(tag))):
            parent = el.getparent()
            if parent is None:
                continue
            if parent.tag in MARKER_PARENTS:
                parent.remove(el)
            else:
                parent.remove(el)
                c["deleted"] += 1

    # 4) run-level insertions / moved-to -> unwrap
    for tag in ("ins", "moveTo"):
        for el in list(root.iter(q(tag))):
            parent = el.getparent()
            if parent is None:
                continue
            if parent.tag in MARKER_PARENTS:
                parent.remove(el)
            else:
                _unwrap(el)
                c["ins"] += 1

    # 5) property-change records and range markers
    for el in list(root.iter()):
        if el.tag in PROP_CHANGE_TAGS or el.tag in RANGE_TAGS:
            if el.getparent() is not None:
                el.getparent().remove(el)
                if el.tag in PROP_CHANGE_TAGS:
                    c["prop_changes"] += 1

    # 6) deleted paragraph marks -> join with the following paragraph
    for p in reversed(flagged):
        parent = p.getparent()
        if parent is None:
            continue
        ppr = p.find(q("pPr"))
        if ppr is not None and ppr.find(q("sectPr")) is not None:
            continue                                  # keep section breaks intact
        content = [ch for ch in p if ch.tag != q("pPr")]
        nxt = p.getnext()
        if nxt is not None and nxt.tag == q("p"):
            idx = 1 if len(nxt) and nxt[0].tag == q("pPr") else 0
            for ch in content:
                nxt.insert(idx, ch)
                idx += 1
            parent.remove(p)
            c["para_merged"] += 1
        elif not content:
            only_block = parent.tag == q("tc") and not [s for s in parent if s is not p and s.tag in (q("p"), q("tbl"))]
            if not only_block:
                parent.remove(p)
                c["para_merged"] += 1
    return c


def accept_all(unpacked: Path) -> tuple[dict[str, int], list[str]]:
    totals = dict(ins=0, deleted=0, para_merged=0, rows_removed=0, prop_changes=0)
    log: list[str] = []
    files: list[Path] = []
    for pat in PARTS_GLOBS:
        files.extend(sorted(unpacked.glob(pat)))
    for f in files:
        tree = etree.parse(str(f), _parser())
        counts = accept_tree(tree.getroot())
        if any(counts.values()):
            tree.write(str(f), xml_declaration=True, encoding="UTF-8", standalone=True)
            log.append(f"{f.relative_to(unpacked).as_posix()}: " + ", ".join(f"{k}={v}" for k, v in counts.items() if v))
        for k, v in counts.items():
            totals[k] += v
    return totals, log
