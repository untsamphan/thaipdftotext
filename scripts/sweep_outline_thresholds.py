#!/usr/bin/env python3
"""Reproducible threshold sweep for outline verification gates.

Sweeps ``tau_sim``, ``min_prob``, ``min_margin``, and Thai-numeral consensus ratio
using the packaged ``model_tier12_k3_int8.bin`` on unseen fonts (no pickle caches).
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont

from thaipdftotext.outline.extract import extract_glyph_record
from thaipdftotext.outline.features import (
    estimate_font_slant,
    estimate_font_vertical_metrics,
    extract_calibrated_hybrid,
    is_tofu_box,
)
from thaipdftotext.outline.model import load_default_model, predict_ensemble
from thaipdftotext.recovery.data import (
    DEFAULT_OUTLINE_MIN_MARGIN,
    DEFAULT_OUTLINE_MIN_PROB,
    DEFAULT_OUTLINE_MIN_SIM,
    DEFAULT_THAI_NUMERAL_MIN_CONSENSUS,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SYSTEM_FONTS = (
    Path("/System/Library/Fonts/Supplemental/Ayuthaya.ttf"),
    Path("/System/Library/Fonts/Supplemental/Krungthep.ttf"),
    Path("/System/Library/Fonts/Supplemental/Sathu.ttf"),
    Path("/System/Library/Fonts/Supplemental/Silom.ttf"),
)
THAI_DIGITS = frozenset(chr(cp) for cp in range(0x0E50, 0x0E5A))


def _extract_font_samples(
    font_path: Path,
    valid_classes: set[str],
    *,
    cp_range: tuple[int, int],
) -> list[tuple[str, str, list[float]]]:
    """Return list of (font_name, expected_char, feature_vec) for a font file."""
    tt = TTFont(str(font_path))
    try:
        cmap = tt.getBestCmap() or {}
        gs = tt.getGlyphSet()
        upm = float(tt["head"].unitsPerEm)
        hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}
        recs: list[dict[str, Any]] = []
        lo, hi = cp_range
        for cp, gname in sorted(cmap.items()):
            if not (lo <= cp <= hi):
                continue
            ch = chr(cp)
            if ch not in valid_classes:
                continue
            adv = float(hmtx[gname][0]) if gname in hmtx else 0.0
            rec = extract_glyph_record(gs, gname, upm, adv, extra={"char": ch})
            if rec is not None and not is_tofu_box(rec):
                recs.append(rec)
    finally:
        tt.close()

    if not recs:
        return []
    slant_k = estimate_font_slant(recs)
    y_base, y_cap = estimate_font_vertical_metrics(recs)
    out: list[tuple[str, str, list[float]]] = []
    for rec in recs:
        fx = extract_calibrated_hybrid(
            rec,
            slant_k=slant_k,
            y_base=y_base,
            y_cap=y_cap,
            use_rel_y=True,
            use_raster=True,
        )
        out.append((font_path.stem, str(rec["char"]), fx))
    return out


def _score_samples(
    model: Any,
    samples: list[tuple[str, str, list[float]]],
) -> list[tuple[str, str, str, float, float, float]]:
    """Precompute (font, expected, pred, max_sim, prob, margin) per glyph."""
    scored: list[tuple[str, str, str, float, float, float]] = []
    for fname, exp, fx in samples:
        ranked, ms = predict_ensemble(model, fx, fx)
        if not ranked:
            continue
        pred, prob = ranked[0]
        margin = float(prob - ranked[1][1]) if len(ranked) > 1 else float(prob)
        scored.append((fname, exp, pred, float(ms), float(prob), margin))
    return scored


def _eval_gate(
    thai_scored: list[tuple[str, str, str, float, float, float]],
    latin_scored: list[tuple[str, str, str, float, float, float]],
    *,
    tau_sim: float,
    min_prob: float,
    min_margin: float,
) -> dict[str, float]:
    accepted = 0
    correct = 0
    wrong = 0
    for _fname, exp, pred, ms, prob, margin in thai_scored:
        if ms >= tau_sim and prob >= min_prob and margin >= min_margin:
            accepted += 1
            if pred == exp:
                correct += 1
            else:
                wrong += 1
    total = len(thai_scored)
    lat_leaks = sum(
        1
        for _fname, _exp, pred, ms, prob, margin in latin_scored
        if ms >= tau_sim and prob >= min_prob and margin >= min_margin and (0x0E01 <= ord(pred) <= 0x0E5B)
    )
    lat_total = len(latin_scored)
    return {
        "cov": (accepted / total * 100.0) if total else 0.0,
        "acc": (correct / accepted * 100.0) if accepted else 0.0,
        "err": (wrong / total * 100.0) if total else 0.0,
        "lat_leaks": float(lat_leaks),
        "lat_pct": (lat_leaks / lat_total * 100.0) if lat_total else 0.0,
    }


def _fmt_row(label: str, m: dict[str, float], *, mark: bool = False) -> str:
    tag = " *(default)*" if mark else ""
    return (
        f"| {label}{tag} | {m['cov']:.1f}% | {m['acc']:.2f}% | "
        f"{m['err']:.2f}% | {int(m['lat_leaks'])} ({m['lat_pct']:.2f}%) |"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Sweep outline verification gate thresholds.")
    parser.add_argument(
        "--font",
        action="append",
        type=Path,
        default=[],
        help="Additional TTF/OTF font path to evaluate (repeatable).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional Markdown output path.",
    )
    args = parser.parse_args()

    font_paths = args.font or [p for p in DEFAULT_SYSTEM_FONTS if p.exists()]
    if not font_paths:
        raise SystemExit("No evaluation fonts found; pass one or more --font paths.")

    model = load_default_model()
    valid_classes = set(model.classes)
    thai_samples: list[tuple[str, str, list[float]]] = []
    latin_samples: list[tuple[str, str, list[float]]] = []
    for fp in font_paths:
        thai_samples.extend(_extract_font_samples(fp, valid_classes, cp_range=(0x0E01, 0x0E5B)))
        latin_samples.extend(_extract_font_samples(fp, valid_classes, cp_range=(0x0021, 0x007E)))

    thai_scored = _score_samples(model, thai_samples)
    latin_scored = _score_samples(model, latin_samples)

    lines: list[str] = [
        "# Outline Verification Threshold Sweep",
        "",
        "- **Model**: `model_tier12_k3_int8.bin` (`Tier1+2_All_203f`)",
        f"- **Fonts ({len(font_paths)})**: {', '.join(f'`{p.name}`' for p in font_paths)}",
        f"- **Glyphs**: `{len(thai_scored)}` Thai (`U+0E01–U+0E5B`), `{len(latin_scored)}` ASCII (`U+0021–U+007E`)",
        (
            f"- **Defaults**: `tau_sim={DEFAULT_OUTLINE_MIN_SIM}`, `min_prob={DEFAULT_OUTLINE_MIN_PROB}`, "
            f"`min_margin={DEFAULT_OUTLINE_MIN_MARGIN}`, `min_consensus={DEFAULT_THAI_NUMERAL_MIN_CONSENSUS}`"
        ),
        "",
        "## 1. `tau_sim` Sweep (`min_prob=0.55`, `min_margin=0.15`)",
        "",
        "| `tau_sim` | Thai Coverage | Accepted Top-1 | False-Accept Err | ASCII→Thai Leaks |",
        "|---|---:|---:|---:|---:|",
    ]
    for tau in (0.70, 0.72, 0.74, 0.76, 0.78, 0.80, 0.82):
        m = _eval_gate(
            thai_scored, latin_scored, tau_sim=tau, min_prob=DEFAULT_OUTLINE_MIN_PROB, min_margin=DEFAULT_OUTLINE_MIN_MARGIN
        )
        lines.append(_fmt_row(f"`{tau:.2f}`", m, mark=(tau == DEFAULT_OUTLINE_MIN_SIM)))

    lines.extend([
        "",
        "## 2. `min_prob` Sweep (`tau_sim=0.76`, `min_margin=0.15`)",
        "",
        "| `min_prob` | Thai Coverage | Accepted Top-1 | False-Accept Err | ASCII→Thai Leaks |",
        "|---|---:|---:|---:|---:|",
    ])
    for mp in (0.40, 0.45, 0.50, 0.55, 0.60, 0.65):
        m = _eval_gate(
            thai_scored, latin_scored, tau_sim=DEFAULT_OUTLINE_MIN_SIM, min_prob=mp, min_margin=DEFAULT_OUTLINE_MIN_MARGIN
        )
        lines.append(_fmt_row(f"`{mp:.2f}`", m, mark=(mp == DEFAULT_OUTLINE_MIN_PROB)))

    lines.extend([
        "",
        "## 3. `min_margin` Sweep (`tau_sim=0.76`, `min_prob=0.55`)",
        "",
        "| `min_margin` | Thai Coverage | Accepted Top-1 | False-Accept Err | ASCII→Thai Leaks |",
        "|---|---:|---:|---:|---:|",
    ])
    for mm in (0.05, 0.10, 0.15, 0.20, 0.25):
        m = _eval_gate(
            thai_scored, latin_scored, tau_sim=DEFAULT_OUTLINE_MIN_SIM, min_prob=DEFAULT_OUTLINE_MIN_PROB, min_margin=mm
        )
        lines.append(_fmt_row(f"`{mm:.2f}`", m, mark=(mm == DEFAULT_OUTLINE_MIN_MARGIN)))

    # 4. Per-font normal ASCII digit Thai-numeral false-positive rate
    lines.extend([
        "",
        "## 4. Normal ASCII Digit False-Trigger Check (`tau_sim=0.76`, `min_prob=0.55`)",
        "",
        "| Font | ASCII digits | Classified as Thai `๐–๙` | Ratio |",
        "|---|---:|---:|---:|",
    ])
    for fp in font_paths:
        f_lat = [r for r in latin_scored if r[0] == fp.stem and r[1] in "0123456789"]
        thai_hits = sum(
            1
            for _fn, _exp, pred, ms, prob, _margin in f_lat
            if ms >= DEFAULT_OUTLINE_MIN_SIM and prob >= DEFAULT_OUTLINE_MIN_PROB and pred in THAI_DIGITS
        )
        ratio = (thai_hits / len(f_lat)) if f_lat else 0.0
        lines.append(f"| `{fp.name}` | {len(f_lat)} | {thai_hits} | {ratio:.2f} |")

    report = "\n".join(lines) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
