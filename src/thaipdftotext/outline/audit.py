"""Phase A offline outline verification and audit diagnostics (Stages 0-4).

Analyzes embedded /Type0, /TrueType, and /Type1 CFF fonts in a PDF against the
packaged int8 Multi-Script outline classifier without mutating ``raw_text`` or
``decoded_text``.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import Any, Protocol

from pypdf import PdfReader

from thaipdftotext.cmap import _parse_tounicode_maps
from thaipdftotext.decode import PUA_TO_THAI, decode_glyphs, is_pua
from thaipdftotext.outline.extract import (
    extract_truetype_glyphs,
    extract_type0_glyphs,
    extract_type1_cff_glyphs,
)
from thaipdftotext.outline.features import (
    estimate_font_slant,
    estimate_font_vertical_metrics,
    extract_calibrated_hybrid,
    is_tofu_box,
)
from thaipdftotext.outline.model import (
    OutlineModel,
    apply_mllr_shift,
    choose_orthographic_candidate,
    compute_nearest_k3_mllr,
    is_thai_char,
    load_default_model,
    predict_ensemble,
    solve_type1_cff_hungarian,
)
from thaipdftotext.recovery.data import ASCII_TO_THAI_DIGIT
from thaipdftotext.recovery.data import DEFAULT_THAI_NUMERAL_MIN_CONSENSUS as THAI_NUMERAL_MIN_RATIO
from thaipdftotext.recovery.data import DEFAULT_THAI_NUMERAL_MIN_DIGITS as THAI_NUMERAL_MIN_DIGITS
from thaipdftotext.ttf import _resolve_dict

AUDIT_SCHEMA_VERSION = 1

_SIMPLE_GLYPH_NAMES: dict[str, str] = {
    "space": " ",
    "exclam": "!",
    "quotedbl": '"',
    "numbersign": "#",
    "dollar": "$",
    "percent": "%",
    "ampersand": "&",
    "quotesingle": "'",
    "parenleft": "(",
    "parenright": ")",
    "asterisk": "*",
    "plus": "+",
    "comma": ",",
    "hyphen": "-",
    "minus": "-",
    "period": ".",
    "slash": "/",
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "colon": ":",
    "semicolon": ";",
    "less": "<",
    "equal": "=",
    "greater": ">",
    "question": "?",
    "at": "@",
    "bracketleft": "[",
    "backslash": "\\",
    "bracketright": "]",
    "underscore": "_",
    "braceleft": "{",
    "bar": "|",
    "braceright": "}",
}


class OracleHook(Protocol):
    """Optional out-of-band OCR oracle interface (e.g. OpenThai2.2-OCR-Text ONNX)."""

    def __call__(self, glyph_report: dict[str, Any], font_meta: dict[str, Any]) -> dict[str, Any] | None: ...


def _glyph_name_to_char(gname: str | None) -> str | None:
    """Resolve unambiguous Adobe Glyph List / uniXXXX names to a single character."""
    if not gname or gname == ".notdef":
        return None
    if len(gname) == 1 and gname.isascii():
        return gname
    if gname in _SIMPLE_GLYPH_NAMES:
        return _SIMPLE_GLYPH_NAMES[gname]
    if gname.startswith("uni") and len(gname) == 7:
        try:
            return chr(int(gname[3:], 16))
        except ValueError:
            return None
    if gname.startswith("u") and 5 <= len(gname) <= 7:
        hex_part = gname[1:]
        if all(ch in "0123456789abcdefABCDEF" for ch in hex_part):
            try:
                return chr(int(hex_part, 16))
            except ValueError:
                return None
    return None


def _extract_tounicode_text(font_dict: dict[str, Any]) -> tuple[str | None, str | None]:
    tu_ref = font_dict.get("/ToUnicode")
    if tu_ref is None:
        return None, None
    tu_obj = tu_ref.get_object() if hasattr(tu_ref, "get_object") else tu_ref
    if tu_obj is None or not hasattr(tu_obj, "get_data"):
        return None, None
    raw = bytes(tu_obj.get_data())
    if not raw:
        return None, None
    sha256 = hashlib.sha256(raw).hexdigest()
    return raw.decode("latin-1", errors="ignore"), sha256


def _extract_tounicode_maps(font_dict: dict[str, Any]) -> tuple[dict[int, str], dict[int, str], str | None]:
    cmap_text, sha256 = _extract_tounicode_text(font_dict)
    if not cmap_text:
        return {}, {}, None
    one_byte, two_byte = _parse_tounicode_maps(cmap_text, sha256)
    return one_byte, two_byte, sha256


def _declared_char_for_glyph(
    subtype: str,
    rec: dict[str, Any],
    one_byte: dict[int, str],
    two_byte: dict[int, str],
) -> tuple[str | None, str | None]:
    """Return (mapped_raw, mapping_source) for a glyph record."""
    if subtype == "/Type0":
        cid = rec.get("cid")
        if isinstance(cid, int) and cid in two_byte:
            return two_byte[cid], "tounicode"
        return None, None

    byte_val = rec.get("byte_val")
    if isinstance(byte_val, int):
        if byte_val in one_byte:
            return one_byte[byte_val], "tounicode"
        ag_ch = _glyph_name_to_char(rec.get("gname"))
        if ag_ch is not None:
            return ag_ch, "differences"
        return None, None

    codepoint = rec.get("codepoint")
    if isinstance(codepoint, int):
        if codepoint in one_byte:
            return one_byte[codepoint], "tounicode"
        if 0 <= codepoint <= 0x10FFFF:
            return chr(codepoint), "cmap"
    ag_ch = _glyph_name_to_char(rec.get("gname"))
    if ag_ch is not None:
        return ag_ch, "glyph_name"
    return None, None


def _glyph_key(subtype: str, rec: dict[str, Any], idx: int) -> str:
    if subtype == "/Type0" and "cid" in rec:
        return f"cid:{rec['cid']}"
    if "byte_val" in rec:
        return f"byte:{rec['byte_val']}"
    if "codepoint" in rec:
        return f"cp:{rec['codepoint']}"
    gname = rec.get("gname")
    if gname:
        return f"g:{gname}"
    return f"idx:{idx}"


def _serialize_top3(top3: list[tuple[str, float]]) -> list[dict[str, Any]]:
    return [{"char": ch, "prob": round(float(prob), 4)} for ch, prob in top3]


def _classify_glyph(
    *,
    is_tofu: bool,
    mapped_raw: str | None,
    decoded_char: str | None,
    pred_char: str | None,
    max_sim: float,
    tau_sim: float,
) -> str:
    """Classify a single glyph into one of the 6 audit statuses."""
    if is_tofu:
        return "tofu_box"

    has_unmapped_pua = bool(
        mapped_raw and any(is_pua(ch) and ch not in PUA_TO_THAI for ch in mapped_raw)
    )
    if has_unmapped_pua:
        return "pua_unmapped"

    if max_sim < tau_sim or pred_char is None:
        return "abstained_ood"

    if decoded_char is None:
        return "abstained_ood"

    if decoded_char in ASCII_TO_THAI_DIGIT and pred_char == ASCII_TO_THAI_DIGIT[decoded_char]:
        return "thai_numeral_in_ascii"

    if pred_char == decoded_char:
        return "verified"

    return "mismap_suspected"


def _has_unmapped_pua(mapped_raw: str | None) -> bool:
    return bool(mapped_raw and any(is_pua(ch) and ch not in PUA_TO_THAI for ch in mapped_raw))


def _format_codepoints(text: str | None) -> str | None:
    if not text:
        return None
    return " ".join(f"U+{ord(ch):04X}" for ch in text)


def _extract_contexts_from_text(text: str, window: int = 4) -> dict[str, list[tuple[str, str]]]:
    """Collect short (left, right) contexts per character from read-only page text."""
    ctxs: dict[str, list[tuple[str, str]]] = {}
    n = len(text)
    for i, ch in enumerate(text):
        if ch.isspace():
            continue
        bucket = ctxs.setdefault(ch, [])
        if len(bucket) >= 12:
            continue
        left = text[max(0, i - window) : i]
        right = text[i + 1 : min(n, i + 1 + window)]
        bucket.append((left, right))
    return ctxs


def audit_font(
    font_dict: dict[str, Any],
    *,
    model: OutlineModel | None = None,
    tau_sim: float | None = None,
    oracle: OracleHook | None = None,
    pages: list[int] | None = None,
    char_contexts: dict[str, list[tuple[str, str]]] | None = None,
) -> dict[str, Any]:
    """Audit a single embedded /Type0, /TrueType, or /Type1 CFF font dictionary."""
    active_model = model if model is not None else load_default_model()
    gate = active_model.tau_sim if tau_sim is None else tau_sim

    subtype = str(font_dict.get("/Subtype", ""))
    base_font = str(font_dict.get("/BaseFont", ""))
    one_byte, two_byte, tounicode_sha = _extract_tounicode_maps(font_dict)

    if subtype == "/Type0":
        recs = extract_type0_glyphs(font_dict)
    elif subtype == "/TrueType":
        recs = extract_truetype_glyphs(font_dict)
    elif subtype == "/Type1":
        recs = extract_type1_cff_glyphs(font_dict)
    else:
        recs = []

    font_meta = {
        "base_font": base_font,
        "subtype": subtype,
        "tounicode_sha256": tounicode_sha,
        "pages": pages or [],
    }

    if not recs:
        return {
            **font_meta,
            "glyph_count": 0,
            "calibration": {"slant_k": 0.0, "y_base": 0.0, "y_cap": 0.0},
            "counts": {
                "verified": 0,
                "mismap_suspected": 0,
                "pua_unmapped": 0,
                "thai_numeral_in_ascii": 0,
                "tofu_box": 0,
                "abstained_ood": 0,
            },
            "macthai_cff_consensus_accuracy": None,
            "thai_numeral_in_ascii": {
                "ascii_digit_glyphs": 0,
                "thai_digit_matches": 0,
                "ratio": 0.0,
                "alert": False,
            },
            "silent_mismap_alert": False,
            "alerts": [],
            "glyphs": [],
        }

    # Stage 0: Tofu detection
    tofu_flags = [is_tofu_box(rec) for rec in recs]

    # Pre-attach declared mappings for Stage 1 calibration hint (clean Thai consonants only).
    declared_raws: list[str | None] = []
    declared_sources: list[str | None] = []
    decoded_chars: list[str | None] = []
    for rec in recs:
        raw_val, src = _declared_char_for_glyph(subtype, rec, one_byte, two_byte)
        declared_raws.append(raw_val)
        declared_sources.append(src)
        dec_val = decode_glyphs(raw_val) if raw_val is not None else None
        decoded_chars.append(dec_val)
        if dec_val is not None and len(dec_val) == 1 and "char" not in rec:
            rec["char"] = dec_val

    # Stage 1: Per-font unsupervised geometric calibration
    non_tofu_recs = [r for r, tf in zip(recs, tofu_flags) if not tf]
    slant_k = estimate_font_slant(non_tofu_recs or recs)
    y_base, y_cap = estimate_font_vertical_metrics(non_tofu_recs or recs)

    # Feature extraction (557-dim calibrated Vector-HOG + blurred 16x16 scanline raster)
    features = [
        extract_calibrated_hybrid(
            rec,
            slant_k=slant_k,
            y_base=y_base,
            y_cap=y_cap,
            use_rel_y=True,
            use_raster=True,
        )
        for rec in recs
    ]

    # Stage 2 & Stage 3: Classification, adaptation, and Hungarian assignment
    keys = [_glyph_key(subtype, rec, i) for i, rec in enumerate(recs)]
    predictions: list[tuple[str | None, float, list[tuple[str, float]]]] = []

    if subtype == "/Type1":
        # Geometric-partitioned Hungarian assignment for whole-font /Type1 CFF
        non_tofu_indices = [i for i, tf in enumerate(tofu_flags) if not tf]
        hungarian_map: dict[int, tuple[str, float, list[tuple[str, float]]]] = {}
        if non_tofu_indices:
            sub_recs = [recs[i] for i in non_tofu_indices]
            sub_feats = [features[i] for i in non_tofu_indices]
            # Only apply Thai-column Hungarian when font looks predominantly Thai;
            # otherwise fall back to unconstrained multi-script ensemble.
            thai_votes = 0
            prelim: list[tuple[list[tuple[str, float]], float]] = []
            for fx in sub_feats:
                ranked, ms = predict_ensemble(active_model, fx, fx)
                prelim.append((ranked, ms))
                if ms >= gate and ranked and is_thai_char(ranked[0][0]):
                    thai_votes += 1
            if thai_votes >= max(3, int(0.6 * len(sub_recs))):
                solved = solve_type1_cff_hungarian(active_model, sub_recs, sub_feats, y_base, y_cap)
                for idx, sol in zip(non_tofu_indices, solved):
                    hungarian_map[idx] = sol
            else:
                for idx, (ranked, ms) in zip(non_tofu_indices, prelim):
                    hungarian_map[idx] = (ranked[0][0], ms, ranked[:3])
        for i in range(len(recs)):
            if tofu_flags[i]:
                predictions.append((None, 0.0, []))
            else:
                predictions.append(hungarian_map[i])
    else:
        # First pass (Stage 2) to gather high-confidence clean items for Stage 3 MLLR
        clean_items: list[tuple[str, str, list[float]]] = []
        stage2_raw: list[tuple[list[tuple[str, float]], float]] = []
        for i, fx in enumerate(features):
            if tofu_flags[i]:
                stage2_raw.append(([], 0.0))
                continue
            ranked, ms = predict_ensemble(active_model, fx, fx)
            stage2_raw.append((ranked, ms))
            dec = decoded_chars[i]
            if (
                dec is not None
                and len(dec) == 1
                and ms >= max(gate, 0.85)
                and ranked
                and ranked[0][0] == dec
                and not _has_unmapped_pua(declared_raws[i])
            ):
                clean_items.append((keys[i], dec, fx))

        for i, fx in enumerate(features):
            if tofu_flags[i]:
                predictions.append((None, 0.0, []))
                continue
            delta, used_cons = compute_nearest_k3_mllr(clean_items, keys[i], active_model.k_by_c)
            if delta is not None:
                fx_adj = apply_mllr_shift(fx, delta)
                # Exclude current glyph's own decoded consonant only if it is cleanly verified;
                # leave other claimed consonants penalized for /Type0 single-base uniqueness.
                ranked, ms = predict_ensemble(
                    active_model,
                    fx_adj,
                    fx_adj,
                    used_consonants=used_cons if subtype == "/Type0" else None,
                )
            else:
                ranked, ms = stage2_raw[i]
            pred_char = ranked[0][0] if ranked else None
            # Stage 4: deterministic 0-KB Thai orthographic tie-breaking
            if pred_char is not None and ranked and char_contexts:
                dec = decoded_chars[i]
                ctxs = char_contexts.get(dec, []) if dec else []
                if ctxs:
                    pred_char = choose_orthographic_candidate(ranked, ctxs)
            predictions.append((pred_char, ms, ranked[:3]))

    # Compare predictions against declared mappings
    status_counts: Counter[str] = Counter()
    glyph_reports: list[dict[str, Any]] = []
    ascii_digit_glyphs = 0
    thai_digit_matches = 0
    comparable_count = 0
    agreed_count = 0

    for i, rec in enumerate(recs):
        raw_val = declared_raws[i]
        dec_val = decoded_chars[i]
        pred_char, max_sim, top3 = predictions[i]
        is_tofu = tofu_flags[i]

        status = _classify_glyph(
            is_tofu=is_tofu,
            mapped_raw=raw_val,
            decoded_char=dec_val,
            pred_char=pred_char,
            max_sim=max_sim,
            tau_sim=gate,
        )
        status_counts[status] += 1

        if dec_val in ASCII_TO_THAI_DIGIT:
            ascii_digit_glyphs += 1
            if status == "thai_numeral_in_ascii":
                thai_digit_matches += 1

        if dec_val is not None and not is_tofu and not _has_unmapped_pua(raw_val) and max_sim >= gate:
            comparable_count += 1
            if status == "verified":
                agreed_count += 1

        g_report: dict[str, Any] = {
            "key": keys[i],
            "gname": rec.get("gname"),
            "status": status,
            "mapping_source": declared_sources[i],
            "declared_char": raw_val,
            "declared_codepoint": _format_codepoints(raw_val),
            "decoded_char": dec_val,
            "predicted_char": pred_char if (not is_tofu and max_sim >= gate) else None,
            "max_sim": round(float(max_sim), 4),
            "top3": _serialize_top3(top3),
        }
        if "cid" in rec:
            g_report["cid"] = rec["cid"]
        if "gid" in rec:
            g_report["gid"] = rec["gid"]
        if "byte_val" in rec:
            g_report["byte_val"] = rec["byte_val"]

        if oracle is not None and status in ("mismap_suspected", "pua_unmapped", "abstained_ood"):
            oracle_res = oracle(g_report, font_meta)
            if oracle_res is not None:
                g_report["oracle"] = oracle_res

        glyph_reports.append(g_report)

    thai_num_ratio = thai_digit_matches / ascii_digit_glyphs if ascii_digit_glyphs > 0 else 0.0
    thai_num_alert = ascii_digit_glyphs >= THAI_NUMERAL_MIN_DIGITS and thai_num_ratio >= THAI_NUMERAL_MIN_RATIO
    silent_mismap_alert = status_counts["mismap_suspected"] > 0

    macthai_acc: float | None = None
    if subtype == "/Type1" and comparable_count > 0:
        macthai_acc = round(agreed_count / comparable_count, 4)

    alerts: list[str] = []
    if silent_mismap_alert:
        alerts.append("mismap_suspected")
    if status_counts["tofu_box"] > 0:
        alerts.append("tofu_box")
    if status_counts["pua_unmapped"] > 0:
        alerts.append("pua_unmapped")
    if thai_num_alert:
        alerts.append("thai_numeral_in_ascii")

    return {
        **font_meta,
        "glyph_count": len(recs),
        "calibration": {
            "slant_k": round(float(slant_k), 4),
            "y_base": round(float(y_base), 4),
            "y_cap": round(float(y_cap), 4),
        },
        "counts": {
            "verified": status_counts["verified"],
            "mismap_suspected": status_counts["mismap_suspected"],
            "pua_unmapped": status_counts["pua_unmapped"],
            "thai_numeral_in_ascii": status_counts["thai_numeral_in_ascii"],
            "tofu_box": status_counts["tofu_box"],
            "abstained_ood": status_counts["abstained_ood"],
        },
        "macthai_cff_consensus_accuracy": macthai_acc,
        "thai_numeral_in_ascii": {
            "ascii_digit_glyphs": ascii_digit_glyphs,
            "thai_digit_matches": thai_digit_matches,
            "ratio": round(thai_num_ratio, 4),
            "alert": thai_num_alert,
        },
        "silent_mismap_alert": silent_mismap_alert,
        "alerts": alerts,
        "glyphs": glyph_reports,
    }


def _collect_fonts_from_resources(
    resources: Any,
    page_num: int,
    found: dict[tuple[Any, ...], tuple[dict[str, Any], list[int]]],
    visited_xobjects: set[tuple[int, int]],
) -> None:
    res_dict = _resolve_dict(resources)
    if res_dict is None:
        return
    fonts_dict = _resolve_dict(res_dict.get("/Font"))
    if fonts_dict is not None:
        for font_ref in fonts_dict.values():
            font_obj = _resolve_dict(font_ref)
            if font_obj is None:
                continue
            subtype = str(font_obj.get("/Subtype", ""))
            if subtype not in ("/Type0", "/TrueType", "/Type1"):
                continue
            if hasattr(font_ref, "idnum") and hasattr(font_ref, "generation"):
                dedup_key: tuple[Any, ...] = ("ref", int(font_ref.idnum), int(font_ref.generation))
            else:
                _, tu_sha = _extract_tounicode_text(font_obj)
                dedup_key = ("val", subtype, str(font_obj.get("/BaseFont", "")), tu_sha)
            if dedup_key not in found:
                found[dedup_key] = (font_obj, [page_num])
            elif page_num not in found[dedup_key][1]:
                found[dedup_key][1].append(page_num)

    xobjs = _resolve_dict(res_dict.get("/XObject"))
    if xobjs is not None:
        for xobj_ref in xobjs.values():
            if hasattr(xobj_ref, "idnum") and hasattr(xobj_ref, "generation"):
                xkey = (int(xobj_ref.idnum), int(xobj_ref.generation))
                if xkey in visited_xobjects:
                    continue
                visited_xobjects.add(xkey)
            xobj = _resolve_dict(xobj_ref)
            if xobj is None or str(xobj.get("/Subtype", "")) != "/Form":
                continue
            _collect_fonts_from_resources(xobj.get("/Resources"), page_num, found, visited_xobjects)


def audit_pdf(
    pdf_path: Path | str,
    *,
    model: OutlineModel | None = None,
    tau_sim: float | None = None,
    oracle: OracleHook | None = None,
) -> dict[str, Any]:
    """Audit every embedded /Type0, /TrueType, and /Type1 CFF font in a PDF."""
    path = Path(pdf_path)
    active_model = model if model is not None else load_default_model()
    gate = active_model.tau_sim if tau_sim is None else tau_sim

    reader = PdfReader(str(path))
    found_fonts: dict[tuple[Any, ...], tuple[dict[str, Any], list[int]]] = {}
    visited_xobjects: set[tuple[int, int]] = set()
    page_contexts: dict[int, dict[str, list[tuple[str, str]]]] = {}

    for page_idx, page in enumerate(reader.pages, start=1):
        _collect_fonts_from_resources(page.get("/Resources"), page_idx, found_fonts, visited_xobjects)
        try:
            text = page.extract_text() or ""
        except (ValueError, KeyError, TypeError, AttributeError):
            text = ""
        if text:
            page_contexts[page_idx] = _extract_contexts_from_text(text)

    font_reports: list[dict[str, Any]] = []
    total_counts: Counter[str] = Counter()
    alert_counts: Counter[str] = Counter()

    for font_obj, pages in found_fonts.values():
        merged_ctx: dict[str, list[tuple[str, str]]] = {}
        for pno in pages:
            for ch, lst in page_contexts.get(pno, {}).items():
                target = merged_ctx.setdefault(ch, [])
                if len(target) < 12:
                    target.extend(lst[: 12 - len(target)])
        report = audit_font(
            font_obj,
            model=active_model,
            tau_sim=gate,
            oracle=oracle,
            pages=pages,
            char_contexts=merged_ctx or None,
        )
        font_reports.append(report)
        for status, cnt in report["counts"].items():
            total_counts[status] += cnt
        for alert in report["alerts"]:
            alert_counts[alert] += 1

    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "pdf": str(path),
        "model": active_model.name,
        "tau_sim": gate,
        "page_count": len(reader.pages),
        "font_count": len(font_reports),
        "summary": {
            "verified": total_counts["verified"],
            "mismap_suspected": total_counts["mismap_suspected"],
            "pua_unmapped": total_counts["pua_unmapped"],
            "thai_numeral_in_ascii": total_counts["thai_numeral_in_ascii"],
            "tofu_box": total_counts["tofu_box"],
            "abstained_ood": total_counts["abstained_ood"],
        },
        "alerts": {
            "mismap_suspected_fonts": alert_counts["mismap_suspected"],
            "tofu_box_fonts": alert_counts["tofu_box"],
            "pua_unmapped_fonts": alert_counts["pua_unmapped"],
            "thai_numeral_in_ascii_fonts": alert_counts["thai_numeral_in_ascii"],
        },
        "fonts": font_reports,
    }
