"""Unified TrueType/CFF outline extraction with defensive PDF-subset handling."""

from __future__ import annotations

import io
from typing import Any

from fontTools.cffLib import CFFFontSet
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont, TTLibError, newTable

from thaipdftotext.ttf import (
    _extract_type0_fontfile2_and_cid_map,
    _resolve_dict,
)


class FlattenContoursPen(BasePen):
    """Flatten TrueType quadratic and CFF cubic curves into closed polylines.

    Composite glyf glyphs are expanded recursively by fontTools' pen replay.
    """

    def __init__(self, glyph_set: Any, steps: int = 8) -> None:
        super().__init__(glyph_set)
        self.steps = steps
        self.contours: list[list[tuple[float, float]]] = []
        self._cur: list[tuple[float, float]] = []
        self._last: tuple[float, float] = (0.0, 0.0)

    def _moveTo(self, p0: tuple[float, float]) -> None:
        if self._cur:
            self._closePath()
        pt = (float(p0[0]), float(p0[1]))
        self._cur = [pt]
        self._last = pt

    def _lineTo(self, p1: tuple[float, float]) -> None:
        pt = (float(p1[0]), float(p1[1]))
        if pt != self._last:
            self._cur.append(pt)
            self._last = pt

    def _qCurveToOne(self, p1: tuple[float, float], p2: tuple[float, float]) -> None:
        x0, y0 = self._last
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        n = self.steps
        for i in range(1, n + 1):
            t = i / n
            mt = 1.0 - t
            x = mt * mt * x0 + 2.0 * mt * t * x1 + t * t * x2
            y = mt * mt * y0 + 2.0 * mt * t * y1 + t * t * y2
            self._cur.append((x, y))
        self._last = (x2, y2)

    def _curveToOne(
        self,
        p1: tuple[float, float],
        p2: tuple[float, float],
        p3: tuple[float, float],
    ) -> None:
        x0, y0 = self._last
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        x3, y3 = float(p3[0]), float(p3[1])
        n = self.steps
        for i in range(1, n + 1):
            t = i / n
            mt = 1.0 - t
            x = mt**3 * x0 + 3.0 * mt**2 * t * x1 + 3.0 * mt * t**2 * x2 + t**3 * x3
            y = mt**3 * y0 + 3.0 * mt**2 * t * y1 + 3.0 * mt * t**2 * y2 + t**3 * y3
            self._cur.append((x, y))
        self._last = (x3, y3)

    def _closePath(self) -> None:
        if len(self._cur) >= 2:
            if self._cur[0] != self._cur[-1]:
                self._cur.append(self._cur[0])
            if len(self._cur) >= 3:
                self.contours.append(self._cur)
        self._cur = []

    def _endPath(self) -> None:
        self._closePath()


def _resolve_cff_glyph_width(gobj: Any, default_adv: float) -> float:
    """Read CFF T2CharString.width AFTER draw(pen) so lazy width decoding completes."""
    w = getattr(gobj, "width", None)
    return float(w) if w is not None else float(default_adv)


def _pad_truncated_hmtx(tt: TTFont) -> None:
    """Zero-pad a truncated PDF-subset hmtx table to expected byte length."""
    if "hmtx" not in tt.reader.tables or "hhea" not in tt or "maxp" not in tt:
        return
    raw_hmtx = bytes(tt.reader["hmtx"])
    num_hmetrics = int(tt["hhea"].numberOfHMetrics)
    num_glyphs = int(tt["maxp"].numGlyphs)
    expected_len = num_hmetrics * 4 + max(0, num_glyphs - num_hmetrics) * 2
    if len(raw_hmtx) < expected_len:
        padded = raw_hmtx + b"\x00" * (expected_len - len(raw_hmtx))
    else:
        padded = raw_hmtx
    hmtx_table = newTable("hmtx")
    hmtx_table.decompile(padded, tt)
    tt["hmtx"] = hmtx_table


def load_ttf_defensive(ttf_bytes: bytes) -> TTFont:
    """Load TrueType bytes defensively, padding truncated PDF-subset hmtx tables."""
    tt = TTFont(io.BytesIO(ttf_bytes), recalcBBoxes=False)
    if "hmtx" in tt.reader.tables:
        try:
            _ = tt["hmtx"]
        except TTLibError as exc:
            if "hmtx" in str(exc).lower():
                _pad_truncated_hmtx(tt)
            else:
                raise
    return tt


def read_ttf_cmap(tt: TTFont) -> dict[int, str]:
    """Read best TrueType cmap, supplemented by (3,0)/(1,0) symbol/MacRoman subtables."""
    merged: dict[int, str] = {}
    best = tt.getBestCmap()
    if best:
        merged.update(best)
    if "cmap" in tt:
        cmap_table = tt["cmap"]
        for platform_id, enc_id in ((3, 10), (3, 1), (0, 4), (0, 3), (3, 0), (1, 0)):
            sub = cmap_table.getcmap(platform_id, enc_id)
            if sub is not None and isinstance(sub.cmap, dict):
                for cp, gname in sub.cmap.items():
                    if cp not in merged:
                        merged[int(cp)] = str(gname)
    return merged


def _extract_encoding_differences(font_dict: dict[str, Any]) -> dict[int, str]:
    enc = _resolve_dict(font_dict.get("/Encoding"))
    diffs: dict[int, str] = {}
    if not enc:
        return diffs
    raw_diffs = enc.get("/Differences")
    dlist = raw_diffs.get_object() if raw_diffs is not None and hasattr(raw_diffs, "get_object") else raw_diffs
    if not isinstance(dlist, list):
        return diffs
    code = 0
    for item in dlist:
        val = item.get_object() if hasattr(item, "get_object") else item
        if isinstance(val, int) and not isinstance(val, bool):
            code = val
        else:
            diffs[code] = str(val).lstrip("/")
            code += 1
    return diffs


def _extract_font_stream(font_dict: dict[str, Any], key: str) -> bytes | None:
    fdesc = _resolve_dict(font_dict.get("/FontDescriptor"))
    if fdesc is None:
        return None
    stream_ref = fdesc.get(key)
    if stream_ref is None:
        return None
    stream_obj = stream_ref.get_object() if hasattr(stream_ref, "get_object") else stream_ref
    if stream_obj is None or not hasattr(stream_obj, "get_data"):
        return None
    data = stream_obj.get_data()
    return bytes(data) if data else None


def extract_glyph_record(
    glyph_set: Any,
    gname: str,
    upm: float,
    adv: float | None,
    *,
    default_adv: float = 0.0,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Extract normalized contour record for a single glyph name."""
    if gname not in glyph_set:
        return None
    pen = FlattenContoursPen(glyph_set, steps=8)
    try:
        gobj = glyph_set[gname]
        gobj.draw(pen)
        if pen._cur:
            pen._closePath()
    except (TTLibError, KeyError, IndexError, ValueError, TypeError, AttributeError, OSError):
        return None
    if adv is None:
        adv = _resolve_cff_glyph_width(gobj, default_adv)
    contours = pen.contours
    if not contours:
        return None
    xs = [p[0] for c in contours for p in c]
    ys = [p[1] for c in contours for p in c]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    if x_max <= x_min and y_max <= y_min:
        return None
    inv_upm = 1.0 / max(upm, 1.0)
    adv_is_zero = adv == 0 or adv > 32767
    adv_clean = 0.0 if adv > 32767 else adv
    norm_contours = [[(x * inv_upm, y * inv_upm) for x, y in c] for c in contours]
    rec: dict[str, Any] = {
        "contours": norm_contours,
        "nc": len(norm_contours),
        "bbox": (x_min * inv_upm, y_min * inv_upm, x_max * inv_upm, y_max * inv_upm),
        "adv_norm": adv_clean * inv_upm,
        "adv_zero": adv_is_zero,
        "upm": upm,
    }
    if extra:
        rec.update(extra)
    return rec


def extract_type0_glyphs(
    font_dict: dict[str, Any],
    *,
    cids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Extract per-glyph contour records for a /Type0 /CIDFontType2 PDF font."""
    extracted = _extract_type0_fontfile2_and_cid_map(font_dict)
    if extracted is None:
        return []
    ttf_bytes, cid_to_gid = extracted
    try:
        tt = load_ttf_defensive(ttf_bytes)
        upm = float(tt["head"].unitsPerEm)
        gset = tt.getGlyphSet()
        order = tt.getGlyphOrder()
        hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}
    except (TTLibError, KeyError, IndexError, ValueError, TypeError, AttributeError, OSError):
        return []
    records: list[dict[str, Any]] = []
    if cids is not None:
        cid_iter = cids
    elif cid_to_gid is not None:
        cid_iter = sorted(cid_to_gid.keys())
    else:
        cid_iter = list(range(len(order)))
    for cid in cid_iter:
        gid = cid_to_gid.get(cid, -1) if cid_to_gid is not None else cid
        if not (0 <= gid < len(order)):
            continue
        gname = order[gid]
        adv = float(hmtx.get(gname, (0, 0))[0])
        rec = extract_glyph_record(
            gset,
            gname,
            upm,
            adv,
            extra={"cid": cid, "gid": gid, "gname": gname},
        )
        if rec is not None:
            records.append(rec)
    tt.close()
    return records


def extract_truetype_glyphs(font_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract per-glyph contour records for a simple /TrueType PDF font."""
    ttf_bytes = _extract_font_stream(font_dict, "/FontFile2")
    if not ttf_bytes:
        return []
    try:
        tt = load_ttf_defensive(ttf_bytes)
        upm = float(tt["head"].unitsPerEm)
        gset = tt.getGlyphSet()
        hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}
        cmap = read_ttf_cmap(tt)
    except (TTLibError, KeyError, IndexError, ValueError, TypeError, AttributeError, OSError):
        return []
    diffs = _extract_encoding_differences(font_dict)
    records: list[dict[str, Any]] = []
    if diffs:
        for code, gname in sorted(diffs.items()):
            adv = float(hmtx.get(gname, (0, 0))[0])
            rec = extract_glyph_record(
                gset,
                gname,
                upm,
                adv,
                extra={"byte_val": code, "gname": gname},
            )
            if rec is not None:
                records.append(rec)
    else:
        for cp, gname in sorted(cmap.items()):
            adv = float(hmtx.get(gname, (0, 0))[0])
            rec = extract_glyph_record(
                gset,
                gname,
                upm,
                adv,
                extra={"codepoint": cp, "gname": gname},
            )
            if rec is not None:
                records.append(rec)
    tt.close()
    return records


def _is_empty_cff_charstring(cs: Any, gname: str) -> bool:
    """Return True if CFF CharString is empty (endchar-only spacing glyph)."""
    if gname not in cs:
        return False
    try:
        glyph = cs[gname]
        glyph.decompile()
        prog = glyph.program
    except (TTLibError, KeyError, IndexError, ValueError, TypeError, AttributeError, OSError):
        return False
    return (len(prog) == 1 and prog[0] == "endchar") or (
        len(prog) == 2 and isinstance(prog[0], (int, float)) and not isinstance(prog[0], bool) and prog[1] == "endchar"
    )


def extract_type1_cff_glyphs_and_empty(font_dict: dict[str, Any]) -> tuple[list[dict[str, Any]], frozenset[int]]:
    """Extract contour records and empty (endchar-only) byte codes in one CFF decompile."""
    cff_bytes = _extract_font_stream(font_dict, "/FontFile3")
    if not cff_bytes:
        return [], frozenset()
    try:
        cff = CFFFontSet()
        cff.decompile(io.BytesIO(cff_bytes), None)
        top = cff[0]
        cs = top.CharStrings
        fm = getattr(top, "FontMatrix", [0.001, 0, 0, 0.001, 0, 0])
        upm = round(1.0 / fm[0]) if fm and fm[0] else 1000.0
        default_w = float(getattr(top.Private, "defaultWidthX", 0.0) or 0.0)
    except (TTLibError, KeyError, IndexError, ValueError, TypeError, ZeroDivisionError, AttributeError, OSError):
        return [], frozenset()
    diffs = _extract_encoding_differences(font_dict)
    cff_enc = getattr(top, "Encoding", None)
    records: list[dict[str, Any]] = []
    empty_codes: set[int] = set()
    seen_gnames: set[str] = set()
    seen_codes: set[int] = set()
    for code, gname in sorted(diffs.items()):
        seen_codes.add(code)
        if gname not in cs:
            continue
        seen_gnames.add(gname)
        rec = extract_glyph_record(
            cs,
            gname,
            upm,
            None,
            default_adv=default_w,
            extra={"byte_val": code, "gname": gname},
        )
        if rec is not None:
            records.append(rec)
        elif _is_empty_cff_charstring(cs, gname):
            empty_codes.add(code)
    if isinstance(cff_enc, list):
        for code, gname in enumerate(cff_enc):
            if code in seen_codes or gname in seen_gnames or gname not in cs:
                continue
            seen_codes.add(code)
            seen_gnames.add(gname)
            rec = extract_glyph_record(
                cs,
                gname,
                upm,
                None,
                default_adv=default_w,
                extra={"byte_val": code, "gname": gname},
            )
            if rec is not None:
                records.append(rec)
            elif _is_empty_cff_charstring(cs, gname):
                empty_codes.add(code)
    for gname in cs.keys():  # noqa: SIM118  # fontTools CharStrings lacks __iter__
        if gname in seen_gnames:
            continue
        rec = extract_glyph_record(
            cs,
            gname,
            upm,
            None,
            default_adv=default_w,
            extra={"gname": gname},
        )
        if rec is not None:
            records.append(rec)
    return records, frozenset(empty_codes)


def extract_type1_cff_glyphs(font_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract per-glyph contour records for a /Type1 font with embedded CFF /FontFile3."""
    records, _ = extract_type1_cff_glyphs_and_empty(font_dict)
    return records


def extract_font_glyphs(font_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Dispatch outline extraction based on PDF font /Subtype."""
    subtype = str(font_dict.get("/Subtype", ""))
    if subtype == "/Type0":
        return extract_type0_glyphs(font_dict)
    if subtype == "/TrueType":
        return extract_truetype_glyphs(font_dict)
    if subtype == "/Type1":
        return extract_type1_cff_glyphs(font_dict)
    return []
