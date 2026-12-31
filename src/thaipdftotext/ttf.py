"""Stdlib TrueType outline helpers and bounded glyph caches."""

from __future__ import annotations

import hashlib
import struct
from collections import OrderedDict
from typing import Any

TTF_CACHE_MAXSIZE = 4096
_TTF_GLYPH_CHECK_CACHE: OrderedDict[
    tuple[str, int, tuple[tuple[float, ...], ...]], tuple[bool, str | None]
] = OrderedDict()
_TTF_RAW_GLYF_SHA_CACHE: OrderedDict[tuple[str, int], str | None] = OrderedDict()


def _resolve_dict(value: Any) -> dict[str, Any] | None:
    obj = value.get_object() if hasattr(value, "get_object") else value
    return obj if isinstance(obj, dict) else None


def _parse_ttf_tables(ttf_bytes: bytes) -> dict[bytes, tuple[int, int]] | None:
    """Parse TrueType sfnt table directory offsets using stdlib struct only."""
    if len(ttf_bytes) < 12:
        return None
    _sfnt_version, num_tables = struct.unpack_from(">IH", ttf_bytes, 0)
    if 12 + num_tables * 16 > len(ttf_bytes):
        return None
    tables: dict[bytes, tuple[int, int]] = {}
    for idx in range(num_tables):
        tag, _checksum, offset, length = struct.unpack_from(">4sIII", ttf_bytes, 12 + idx * 16)
        if offset + length <= len(ttf_bytes):
            tables[tag] = (offset, length)
    return tables


def _extract_ttf_glyf_from_tables(
    ttf_bytes: bytes,
    tables: dict[bytes, tuple[int, int]],
    gid: int,
) -> bytes | None:
    """Extract the raw glyf table slice for gid from already-parsed TTF tables."""
    if not all(tag in tables for tag in (b"head", b"loca", b"maxp", b"glyf")):
        return None
    head_off, head_len = tables[b"head"]
    loca_off, loca_len = tables[b"loca"]
    maxp_off, maxp_len = tables[b"maxp"]
    glyf_off, glyf_len = tables[b"glyf"]
    if head_len < 52 or maxp_len < 6:
        return None
    index_to_loc_fmt = struct.unpack_from(">h", ttf_bytes, head_off + 50)[0]
    num_glyphs = struct.unpack_from(">H", ttf_bytes, maxp_off + 4)[0]
    if not (0 <= gid < num_glyphs):
        return None
    if index_to_loc_fmt == 0 and (gid + 2) * 2 <= loca_len:
        g_start = struct.unpack_from(">H", ttf_bytes, loca_off + gid * 2)[0] * 2
        g_end = struct.unpack_from(">H", ttf_bytes, loca_off + (gid + 1) * 2)[0] * 2
    elif index_to_loc_fmt == 1 and (gid + 2) * 4 <= loca_len:
        g_start = struct.unpack_from(">I", ttf_bytes, loca_off + gid * 4)[0]
        g_end = struct.unpack_from(">I", ttf_bytes, loca_off + (gid + 1) * 4)[0]
    else:
        return None
    if 0 <= g_start < g_end <= glyf_len:
        return ttf_bytes[glyf_off + g_start : glyf_off + g_end]
    return None


def _raw_ttf_glyf_slice(ttf_bytes: bytes, gid: int) -> bytes | None:
    """Return the raw glyf table slice for gid using stdlib struct only."""
    tables = _parse_ttf_tables(ttf_bytes)
    if tables is None:
        return None
    return _extract_ttf_glyf_from_tables(ttf_bytes, tables, gid)


def _decode_simple_glyph_contour_bboxes(
    raw_glyf: bytes,
) -> tuple[int, int, int, int, list[tuple[int, int, int, int]]] | None:
    """Decode xMin/yMin/xMax/yMax and per-contour bboxes for an nc=2 simple TrueType glyph."""
    if len(raw_glyf) < 16:
        return None
    nc, x_min, y_min, x_max, y_max = struct.unpack_from(">hhhhh", raw_glyf, 0)
    if nc != 2:
        return None
    end0, end1, ins_len = struct.unpack_from(">HHH", raw_glyf, 10)
    if end1 < end0:
        return None
    n_pts = end1 + 1
    pos = 16 + ins_len
    if pos > len(raw_glyf):
        return None
    flags: list[int] = []
    while len(flags) < n_pts:
        if pos >= len(raw_glyf):
            return None
        flag = raw_glyf[pos]
        pos += 1
        flags.append(flag)
        if flag & 0x08:  # repeat flag
            if pos >= len(raw_glyf):
                return None
            repeat = raw_glyf[pos]
            pos += 1
            flags.extend([flag] * repeat)
    if len(flags) != n_pts:
        return None
    xs: list[int] = []
    cur_x = 0
    for flag in flags:
        if flag & 0x02:  # x-short vector
            if pos >= len(raw_glyf):
                return None
            dx = raw_glyf[pos]
            pos += 1
            cur_x += dx if (flag & 0x10) else -dx
        elif not (flag & 0x10):  # signed 16-bit delta
            if pos + 2 > len(raw_glyf):
                return None
            cur_x += struct.unpack_from(">h", raw_glyf, pos)[0]
            pos += 2
        xs.append(cur_x)
    ys: list[int] = []
    cur_y = 0
    for flag in flags:
        if flag & 0x04:  # y-short vector
            if pos >= len(raw_glyf):
                return None
            dy = raw_glyf[pos]
            pos += 1
            cur_y += dy if (flag & 0x20) else -dy
        elif not (flag & 0x20):  # signed 16-bit delta
            if pos + 2 > len(raw_glyf):
                return None
            cur_y += struct.unpack_from(">h", raw_glyf, pos)[0]
            pos += 2
        ys.append(cur_y)
    bboxes: list[tuple[int, int, int, int]] = []
    for start, end in ((0, end0), (end0 + 1, end1)):
        c_xs = xs[start : end + 1]
        c_ys = ys[start : end + 1]
        bboxes.append((min(c_xs), min(c_ys), max(c_xs), max(c_ys)))
    return x_min, y_min, x_max, y_max, bboxes


def _inspect_ttf_nikhahit_glyph(
    ttf_bytes: bytes,
    gid: int,
    geometric_criteria: dict[str, Any],
) -> tuple[bool, str | None]:
    """Return (matches_nikhahit_geometry, glyf_sha256) using stdlib TTF parsing only."""
    ttf_sha = hashlib.sha256(ttf_bytes).hexdigest()
    crit_key = (
        tuple(geometric_criteria["y_min_norm"]),
        tuple(geometric_criteria["y_max_norm"]),
        tuple(geometric_criteria["width_norm"]),
        tuple(geometric_criteria["aspect_ratio"]),
    )
    cache_key = (ttf_sha, gid, crit_key)
    if cache_key in _TTF_GLYPH_CHECK_CACHE:
        _TTF_GLYPH_CHECK_CACHE.move_to_end(cache_key)
        return _TTF_GLYPH_CHECK_CACHE[cache_key]
    result: tuple[bool, str | None] = (False, None)
    tables = _parse_ttf_tables(ttf_bytes)
    required = (b"head", b"hhea", b"hmtx", b"loca", b"maxp", b"glyf")
    if tables is not None and all(tag in tables for tag in required):
        head_off, head_len = tables[b"head"]
        hhea_off, hhea_len = tables[b"hhea"]
        hmtx_off, hmtx_len = tables[b"hmtx"]
        maxp_off, maxp_len = tables[b"maxp"]
        if head_len >= 52 and hhea_len >= 36 and maxp_len >= 6:
            upm = struct.unpack_from(">H", ttf_bytes, head_off + 18)[0]
            num_hmetrics = struct.unpack_from(">H", ttf_bytes, hhea_off + 34)[0]
            num_glyphs = struct.unpack_from(">H", ttf_bytes, maxp_off + 4)[0]
            if upm > 0 and num_hmetrics > 0 and 0 <= gid < num_glyphs:
                hmtx_idx = min(gid, num_hmetrics - 1)
                if hmtx_idx * 4 + 2 <= hmtx_len:
                    adv = struct.unpack_from(">H", ttf_bytes, hmtx_off + hmtx_idx * 4)[0]
                    if adv == 0:
                        raw_glyf = _extract_ttf_glyf_from_tables(ttf_bytes, tables, gid)
                        if raw_glyf is not None:
                            decoded = _decode_simple_glyph_contour_bboxes(raw_glyf)
                            if decoded is not None:
                                x_min, y_min, x_max, y_max, (c0, c1) = decoded
                                b0_in = c0[0] < c1[0] and c0[1] < c1[1] and c0[2] > c1[2] and c0[3] > c1[3]
                                b1_in = c1[0] < c0[0] and c1[1] < c0[1] and c1[2] > c0[2] and c1[3] > c0[3]
                                w_norm = (x_max - x_min) / upm
                                h_norm = (y_max - y_min) / upm
                                y_min_norm = y_min / upm
                                y_max_norm = y_max / upm
                                aspect = (w_norm / h_norm) if h_norm > 0 else 0.0
                                y_min_lo, y_min_hi = geometric_criteria["y_min_norm"]
                                y_max_lo, y_max_hi = geometric_criteria["y_max_norm"]
                                w_lo, w_hi = geometric_criteria["width_norm"]
                                a_lo, a_hi = geometric_criteria["aspect_ratio"]
                                if (
                                    (b0_in or b1_in)
                                    and y_min_lo <= y_min_norm <= y_min_hi
                                    and y_max_lo <= y_max_norm <= y_max_hi
                                    and w_lo <= w_norm <= w_hi
                                    and w_lo <= h_norm <= w_hi
                                    and a_lo <= aspect <= a_hi
                                ):
                                    result = (True, hashlib.sha256(raw_glyf).hexdigest())
    _TTF_GLYPH_CHECK_CACHE[cache_key] = result
    _TTF_GLYPH_CHECK_CACHE.move_to_end(cache_key)
    while len(_TTF_GLYPH_CHECK_CACHE) > TTF_CACHE_MAXSIZE:
        _TTF_GLYPH_CHECK_CACHE.popitem(last=False)
    return result


def _raw_ttf_glyf_sha256(ttf_bytes: bytes, gid: int) -> str | None:
    """Return SHA-256 of the raw glyf table slice for gid using stdlib struct only."""
    ttf_sha = hashlib.sha256(ttf_bytes).hexdigest()
    cache_key = (ttf_sha, gid)
    if cache_key in _TTF_RAW_GLYF_SHA_CACHE:
        _TTF_RAW_GLYF_SHA_CACHE.move_to_end(cache_key)
        return _TTF_RAW_GLYF_SHA_CACHE[cache_key]
    raw_glyf = _raw_ttf_glyf_slice(ttf_bytes, gid)
    result = hashlib.sha256(raw_glyf).hexdigest() if raw_glyf is not None else None
    _TTF_RAW_GLYF_SHA_CACHE[cache_key] = result
    _TTF_RAW_GLYF_SHA_CACHE.move_to_end(cache_key)
    while len(_TTF_RAW_GLYF_SHA_CACHE) > TTF_CACHE_MAXSIZE:
        _TTF_RAW_GLYF_SHA_CACHE.popitem(last=False)
    return result


def _decode_cid_to_gid_map_stream(stream_data: bytes) -> dict[int, int]:
    """Decode a PDF 1.7 §9.7.4.2 binary /CIDToGIDMap stream (2-byte big-endian unsigned GIDs)."""
    cid_to_gid: dict[int, int] = {}
    usable_len = len(stream_data) - (len(stream_data) % 2)
    for offset in range(0, usable_len, 2):
        cid = offset // 2
        gid = struct.unpack_from(">H", stream_data, offset)[0]
        cid_to_gid[cid] = gid
    return cid_to_gid


def _extract_type0_fontfile2_and_cid_map(
    font_dict: dict[str, Any],
) -> tuple[bytes, dict[int, int] | None] | None:
    """Return (ttf_bytes, cid_to_gid_map) for a /Type0 /CIDFontType2 font.

    cid_to_gid_map is None for /Identity (omitted or explicit/indirect /Identity),
    or a dict[cid, gid] when /CIDToGIDMap is a binary stream table.
    """
    descendants = font_dict.get("/DescendantFonts")
    desc_list = (
        descendants.get_object() if descendants is not None and hasattr(descendants, "get_object") else descendants
    )
    if not isinstance(desc_list, list) or not desc_list:
        return None
    dfont = _resolve_dict(desc_list[0])
    if dfont is None or str(dfont.get("/Subtype", "")) != "/CIDFontType2":
        return None
    cid_to_gid_map: dict[int, int] | None = None
    cid_to_gid = dfont.get("/CIDToGIDMap")
    if cid_to_gid is not None:
        cid_to_gid_obj = cid_to_gid.get_object() if hasattr(cid_to_gid, "get_object") else cid_to_gid
        if hasattr(cid_to_gid_obj, "get_data"):
            map_data = cid_to_gid_obj.get_data()
            if not map_data:
                return None
            cid_to_gid_map = _decode_cid_to_gid_map_stream(bytes(map_data))
        elif str(cid_to_gid_obj) != "/Identity":
            return None
    fdesc = _resolve_dict(dfont.get("/FontDescriptor"))
    if fdesc is None:
        return None
    ff2 = fdesc.get("/FontFile2")
    if ff2 is None:
        return None
    ff2_obj = ff2.get_object() if hasattr(ff2, "get_object") else ff2
    if ff2_obj is None or not hasattr(ff2_obj, "get_data"):
        return None
    data = ff2_obj.get_data()
    if not data:
        return None
    return bytes(data), cid_to_gid_map


def _extract_type0_fontfile2_bytes(font_dict: dict[str, Any]) -> bytes | None:
    """Return embedded /FontFile2 TTF bytes for a /Type0 /CIDFontType2 font with identity CID-to-GID mapping.

    Per PDF 1.7 §9.7.4.2 (Table 117), an omitted /CIDToGIDMap defaults to /Identity.
    Stream-based /CIDToGIDMap tables are rejected here for identity-only callers; use
    _extract_type0_fontfile2_and_cid_map() to decode stream tables.
    """
    extracted = _extract_type0_fontfile2_and_cid_map(font_dict)
    if extracted is None:
        return None
    ttf_bytes, cid_to_gid_map = extracted
    if cid_to_gid_map is not None:
        return None
    return ttf_bytes
