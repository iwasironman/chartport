"""Chart PDFs read with pdfium (Chrome's PDF engine), as pdfplumber-shaped pages.

pdfminer (under pdfplumber) is pure Python and steps through every drawing operator: a three-page
chart took 23 s on a small NAS. pdfium reads it in well under a second. These pages carry what the
reader uses, with pdfminer's geometry, so the output is the same: `chars` (text, x0, x1, top,
bottom, size, fontname, non_stroking_color) and `curves` (bounding boxes of curved outlines, for the
sharps and flats drawn in chord rows). Checked against pdfplumber on 171 exported charts: 170 the
same, and one title where both had to guess at a glyph the PDF's font can't name.
"""
from __future__ import annotations

import ctypes
import math

import pypdfium2 as pdfium
import pypdfium2.raw as raw


class Page:
    def __init__(self, page):
        self.width, self.height = page.get_size()
        self.chars = _chars(page, self.height)
        self.curves = _curves(page, self.height)


def _scale(m):
    return math.hypot(m.c, m.d) or 1.0


def _obj_text(obj, tp):
    n = raw.FPDFTextObj_GetText(obj, tp, None, 0)
    if n <= 0:
        return ""
    buf = (ctypes.c_ushort * n)()
    raw.FPDFTextObj_GetText(obj, tp, buf, n)
    return bytes(buf).decode("utf-16-le").rstrip("\x00")


def _chars(page, H):
    """Each glyph the PDF draws, as pdfminer reports it. pdfium's text list leaves out the PDF's own
    space glyphs (and adds spaces of its own at gaps), so the spaces are taken from the text objects:
    an object that draws nothing visible is a space, and a space inside an object's text is one."""
    tp = page.get_textpage()
    x, y = ctypes.c_double(), ctypes.c_double()
    cr, cg, cb, ca = (ctypes.c_uint() for _ in range(4))
    d, w = ctypes.c_float(), ctypes.c_float()
    name = ctypes.create_string_buffer(256)
    m = raw.FS_MATRIX()
    by_obj = {}
    for i in range(raw.FPDFText_CountChars(tp.raw)):
        if raw.FPDFText_IsGenerated(tp.raw, i) == 1:
            continue
        u = raw.FPDFText_GetUnicode(tp.raw, i)
        if u in (0, 0xFFFE, 13, 10):
            continue
        obj = raw.FPDFText_GetTextObject(tp.raw, i)
        raw.FPDFPageObj_GetMatrix(obj, m)
        size = raw.FPDFText_GetFontSize(tp.raw, i) * _scale(m)
        raw.FPDFText_GetCharOrigin(tp.raw, i, x, y)
        rect = raw.FS_RECTF()
        raw.FPDFText_GetLooseCharBox(tp.raw, i, ctypes.byref(rect))
        font = raw.FPDFTextObj_GetFont(obj)
        raw.FPDFFont_GetDescent(font, ctypes.c_float(size), d)
        raw.FPDFFont_GetBaseFontName(font, name, 256)
        raw.FPDFText_GetFillColor(tp.raw, i, cr, cg, cb, ca)
        bottom = y.value + d.value
        # (code 2 is pdfium's mark for a hyphen it took for a line break)
        by_obj.setdefault(ctypes.cast(obj, ctypes.c_void_p).value, []).append({
            "text": "-" if u == 2 else chr(u), "x0": rect.left, "x1": rect.right, "top": H - (bottom + size), "bottom": H - bottom,
            "size": size, "fontname": name.value.decode("latin-1"),
            "non_stroking_color": (cr.value / 255, cg.value / 255, cb.value / 255)})

    def glyph(obj, x0, like=None, ch=" "):
        raw.FPDFPageObj_GetMatrix(obj, m)
        fs = ctypes.c_float()
        raw.FPDFTextObj_GetFontSize(obj, fs)
        size = fs.value * _scale(m)
        font = raw.FPDFTextObj_GetFont(obj)
        if not raw.FPDFFont_GetGlyphWidth(font, ord(ch), ctypes.c_float(size), w):
            w.value = 0.26 * size
        if like is not None:
            return dict(like, text=ch, x0=x0, x1=x0 + w.value)
        raw.FPDFFont_GetDescent(font, ctypes.c_float(size), d)
        raw.FPDFFont_GetBaseFontName(font, name, 256)
        raw.FPDFPageObj_GetFillColor(obj, cr, cg, cb, ca)
        bottom = m.f + d.value
        return {"text": ch, "x0": x0, "x1": x0 + w.value, "top": H - (bottom + size), "bottom": H - bottom,
                "size": size, "fontname": name.value.decode("latin-1"),
                "non_stroking_color": (cr.value / 255, cg.value / 255, cb.value / 255)}

    out = []
    for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=5):
        run = by_obj.get(ctypes.cast(o.raw, ctypes.c_void_p).value)
        if not run:
            # pdfium left it out of its text list: a lone space, or a hyphen it took for a line-end
            # break. Its glyphs, from the object's own text and the font's widths.
            text = _obj_text(o.raw, tp.raw).rstrip()
            if not text:
                # Nothing in pdfium's text: a space draws no ink. A glyph with ink but no character
                # is one the PDF's font can't name (it prints as a box): left out.
                l, b, r, t = (ctypes.c_float() for _ in range(4))
                raw.FPDFPageObj_GetBounds(o.raw, l, b, r, t)
                if r.value - l.value > 0.2:
                    continue
                text = " "
            raw.FPDFPageObj_GetMatrix(o.raw, m)
            at, prev = m.e, None
            for ch in text:
                prev = glyph(o.raw, at, like=prev, ch=ch)
                out.append(prev)
                at = prev["x1"]
            continue
        text = _obj_text(o.raw, tp.raw).replace("\x02", "-")
        j = 0
        for ch in text:
            if j < len(run) and ch == run[j]["text"]:
                out.append(run[j]); j += 1
            elif ch == " " and 0 < j < len(run):          # a space between two of this object's glyphs
                out.append(glyph(o.raw, run[j - 1]["x1"], like=run[j - 1]))
        out.extend(run[j:])
    return out


def _curves(page, H):
    out = []
    m = raw.FS_MATRIX()
    px, py = ctypes.c_float(), ctypes.c_float()
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=5):
        raw.FPDFPageObj_GetMatrix(obj.raw, m)
        sub, kinds = [], []
        def flush():
            if len(sub) >= 2 and not _line_or_rect(sub, kinds):
                xs = [p[0] for p in sub]; ys = [p[1] for p in sub]
                out.append({"x0": min(xs), "x1": max(xs), "top": H - max(ys), "bottom": H - min(ys),
                            "width": max(xs) - min(xs), "height": max(ys) - min(ys)})
        for k in range(raw.FPDFPath_CountSegments(obj.raw)):
            seg = raw.FPDFPath_GetPathSegment(obj.raw, k)
            raw.FPDFPathSegment_GetPoint(seg, px, py)
            t = raw.FPDFPathSegment_GetType(seg)
            pt = (m.a * px.value + m.c * py.value + m.e, m.b * px.value + m.d * py.value + m.f)
            if t == raw.FPDF_SEGMENT_MOVETO:
                flush(); sub, kinds = [pt], ["m"]
            else:
                sub.append(pt); kinds.append("c" if t == raw.FPDF_SEGMENT_BEZIERTO else "l")
        flush()
    return out


def _line_or_rect(pts, kinds):
    if "c" in kinds:
        return False
    uniq = []
    for p in pts:
        if not uniq or p != uniq[-1]:
            uniq.append(p)
    if len(uniq) > 1 and uniq[-1] == uniq[0]:
        uniq.pop()
    if len(uniq) <= 2:
        return True
    if len(uniq) == 4:
        xs = {round(p[0], 3) for p in uniq}; ys = {round(p[1], 3) for p in uniq}
        return len(xs) == 2 and len(ys) == 2
    return False


class Document:
    def __init__(self, source):
        self.pdf = pdfium.PdfDocument(source)    # a path, bytes or a binary file object
        self.pages = [Page(p) for p in self.pdf]
    def __enter__(self): return self
    def __exit__(self, *a): self.pdf.close()
