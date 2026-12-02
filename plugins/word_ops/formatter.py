"""A4 + margin normaliser, table-overflow and inline-image fixer (python/lxml, no external tools)."""
from __future__ import annotations

from pathlib import Path

from lxml import etree

from .accept_changes import W, q

WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"

A4_W, A4_H = 11906, 16838          # twips (21.0 x 29.7 cm)
MARGIN_PRESETS = {
    "vn_admin": dict(top=1134, bottom=1134, left=1701, right=1134),   # NĐ30/2020: 2/2/3/2 cm
    "normal": dict(top=1440, bottom=1440, left=1440, right=1440),     # 2.54 cm
    "narrow": dict(top=720, bottom=720, left=720, right=720),         # 1.27 cm
    "keep": None,
}
SECT_ORDER = ["headerReference", "footerReference", "footnotePr", "endnotePr", "type", "pgSz", "pgMar",
              "paperSrc", "pgBorders", "lnNumType", "pgNumType", "cols", "formProt", "vAlign", "noEndnote",
              "titlePg", "textDirection", "bidi", "rtlGutter", "docGrid", "printerSettings", "sectPrChange"]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ensure(sect: etree._Element, name: str) -> etree._Element:
    found = sect.find(q(name))
    if found is not None:
        return found
    new = etree.Element(q(name))
    my = SECT_ORDER.index(name)
    for i, child in enumerate(sect):
        loc = _local(child.tag)
        if loc in SECT_ORDER and SECT_ORDER.index(loc) > my:
            sect.insert(i, new)
            return new
    sect.append(new)
    return new


def _int(v, default=0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def apply_section(sect: etree._Element, margins: dict | None, keep_orientation: bool) -> dict:
    pg = _ensure(sect, "pgSz")
    w0, h0 = _int(pg.get(q("w")), A4_W), _int(pg.get(q("h")), A4_H)
    landscape = pg.get(q("orient")) == "landscape" or w0 > h0
    landscape = landscape and keep_orientation
    pg.set(q("w"), str(A4_H if landscape else A4_W))
    pg.set(q("h"), str(A4_W if landscape else A4_H))
    if landscape:
        pg.set(q("orient"), "landscape")
    elif q("orient") in pg.attrib:
        del pg.attrib[q("orient")]
    pm = _ensure(sect, "pgMar")
    cur = {k: _int(pm.get(q(k)), d) for k, d in
           dict(top=1440, right=1440, bottom=1440, left=1440, header=708, footer=708, gutter=0).items()}
    if margins:
        cur.update(margins)
    for k, v in cur.items():
        pm.set(q(k), str(v))
    width = (A4_H if landscape else A4_W) - cur["left"] - cur["right"] - cur["gutter"]
    return {"avail": width, "landscape": landscape}


def _scale_table(tbl: etree._Element, limit: int) -> str | None:
    tblpr = tbl.find(q("tblPr"))
    grid = tbl.find(q("tblGrid"))
    if tblpr is None or grid is None:
        return None
    ind_el = tblpr.find(q("tblInd"))
    ind = _int(ind_el.get(q("w"))) if ind_el is not None and ind_el.get(q("type"), "dxa") == "dxa" else 0
    limit = limit - max(ind, 0)
    cols = [gc for gc in grid.findall(q("gridCol"))]
    widths = [_int(gc.get(q("w"))) for gc in cols]
    total = sum(widths)
    tblw = tblpr.find(q("tblW"))
    wtype = tblw.get(q("type")) if tblw is not None else None
    wval = _int(tblw.get(q("w"))) if tblw is not None else 0
    notes = []
    changed = False
    if wtype == "dxa" and wval > limit + 10:
        tblw.set(q("w"), str(limit)); notes.append(f"tblW {wval}->{limit}"); changed = True
    elif wtype == "pct" and wval > 5000:
        tblw.set(q("w"), "5000"); notes.append("tblW pct->100%"); changed = True
    if total > limit + 10 and widths:
        factor = limit / total
        new = [int(w * factor) for w in widths]
        new[-1] += limit - sum(new)
        for gc, nw in zip(cols, new):
            gc.set(q("w"), str(nw))
        for tcw in tbl.iter(q("tcW")):
            if tcw.get(q("type")) == "dxa":
                tcw.set(q("w"), str(int(_int(tcw.get(q("w"))) * factor)))
        if wtype in (None, "auto", "nil"):
            if tblw is None:
                tblw = etree.Element(q("tblW"))
                st = tblpr.find(q("tblStyle"))
                tblpr.insert(0 if st is None else 1, tblw)
            tblw.set(q("type"), "dxa"); tblw.set(q("w"), str(limit))
        notes.append(f"grid {total}->{limit}")
        changed = True
    return ", ".join(notes) if changed else None


def _scale_inline(inline: etree._Element, limit_emu: int) -> str | None:
    ext = inline.find(f"{{{WP}}}extent")
    if ext is None:
        return None
    cx, cy = _int(ext.get("cx")), _int(ext.get("cy"))
    if cx <= limit_emu or cx == 0:
        return None
    r = limit_emu / cx
    ext.set("cx", str(int(cx * r))); ext.set("cy", str(int(cy * r)))
    for e in inline.iter(f"{{{A}}}ext"):
        if e.get("cx") and e.getparent() is not None and e.getparent().tag == f"{{{A}}}xfrm":
            e.set("cx", str(int(_int(e.get("cx")) * r))); e.set("cy", str(int(_int(e.get("cy")) * r)))
    return f"ảnh {cx // 360000 / 10:.1f}cm → {int(cx * r) // 360000 / 10:.1f}cm"


def format_document(unpacked: Path, margin_preset: str = "vn_admin", fix_tables: bool = True,
                    fix_images: bool = True, keep_orientation: bool = True) -> tuple[dict, list[str]]:
    doc = unpacked / "word" / "document.xml"
    tree = etree.parse(str(doc), etree.XMLParser(resolve_entities=False, no_network=True))
    root = tree.getroot()
    body = root.find(q("body"))
    margins = MARGIN_PRESETS.get(margin_preset)
    log: list[str] = []
    stats = dict(sections=0, tables_checked=0, tables_fixed=0, images_fixed=0)

    def resolve(pending, sect):
        info = apply_section(sect, margins, keep_orientation)
        stats["sections"] += 1
        limit = info["avail"]
        for el in pending:
            tables = [el] if el.tag == q("tbl") else []
            if fix_tables:
                for t in tables:
                    stats["tables_checked"] += 1
                    note = _scale_table(t, limit)
                    if note:
                        stats["tables_fixed"] += 1
                        log.append(f"Bảng #{stats['tables_checked']}: {note} (twips)")
            if fix_images and el.tag == q("p"):
                for inl in el.iter(f"{{{WP}}}inline"):
                    note = _scale_inline(inl, limit * 635)
                    if note:
                        stats["images_fixed"] += 1
                        log.append(note)

    pending: list[etree._Element] = []
    for child in list(body):
        if child.tag == q("sectPr"):
            continue
        pending.append(child)
        if child.tag == q("p"):
            ppr = child.find(q("pPr"))
            sect = ppr.find(q("sectPr")) if ppr is not None else None
            if sect is not None:
                resolve(pending, sect)
                pending = []
    final = body.find(q("sectPr"))
    if final is None:
        final = etree.SubElement(body, q("sectPr"))
    resolve(pending, final)
    tree.write(str(doc), xml_declaration=True, encoding="UTF-8", standalone=True)
    return stats, log
