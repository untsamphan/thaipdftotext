"""Unit tests for the packaged Tier 1+2 K=3 int8 outline model and Stage 2-4 inference."""

from __future__ import annotations

import importlib.resources
import math
from pathlib import Path

import pytest

from thaipdftotext.outline import (
    DEFAULT_TAU_SIM,
    DEFAULT_UNIQ_PENALTY,
    UNIQUE_BASE_CONSONANTS,
    choose_orthographic_candidate,
    compute_nearest_k3_mllr,
    estimate_font_slant,
    estimate_font_vertical_metrics,
    extract_calibrated_hybrid,
    extract_glyph_record,
    hungarian_max_weight,
    is_thai_char,
    is_tofu_box,
    l2_norm,
    load_default_model,
    orthographic_bonus,
    predict_ensemble,
    predict_with_abstention,
    run_script_prior,
    should_suppress_by_run_script,
    solve_type1_cff_hungarian,
)


def _make_rect_rec(x0: float, y0: float, x1: float, y1: float, *, adv_zero: bool = False) -> dict[str, object]:
    contour = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return {
        "contours": [contour],
        "bbox": (x0, y0, x1, y1),
        "nc": 1,
        "adv_zero": adv_zero,
        "adv_norm": 0.0 if adv_zero else (x1 - x0),
    }


def test_package_data_loads_and_meets_size_budget() -> None:
    root = importlib.resources.files("thaipdftotext.outline")
    bin_data = root.joinpath("model_tier12_k3_int8.bin").read_bytes()
    card_text = root.joinpath("MODEL_CARD.md").read_text(encoding="utf-8")

    assert len(bin_data) <= 550 * 1024, f"Model binary too large: {len(bin_data)} bytes"
    assert "Tier1+2_All_203f" in card_text

    model = load_default_model()
    assert model.dim == 557
    assert model.hidden == 256
    assert len(model.classes) == 190
    assert len(model.thai_classes) == 87
    assert len(model.protos) == 570
    assert len(model.p_chars) == 570
    assert model.tau_sim == DEFAULT_TAU_SIM
    assert model.uniq_penalty == DEFAULT_UNIQ_PENALTY


def test_int8_ensemble_predicts_perturbed_thai_and_latin_vectors() -> None:
    model = load_default_model()
    ko_kai = l2_norm([v + (0.015 if i % 2 == 0 else -0.015) for i, v in enumerate(model.k_by_c["ก"][0])])
    latin_a = l2_norm([v + (0.015 if i % 2 == 0 else -0.015) for i, v in enumerate(model.k_by_c["A"][0])])

    thai_ranked, thai_sim = predict_ensemble(model, ko_kai)
    assert thai_sim > model.tau_sim
    assert math.isclose(sum(p for _, p in thai_ranked), 1.0, rel_tol=1e-5, abs_tol=1e-5)
    assert thai_ranked[0][0] == "ก"
    assert is_thai_char(thai_ranked[0][0])

    lat_ranked, lat_sim = predict_ensemble(model, latin_a)
    assert lat_sim > model.tau_sim
    assert lat_ranked[0][0] == "A"
    assert not is_thai_char(lat_ranked[0][0])


def test_default_model_recognizes_unseen_system_thai_font() -> None:
    font_path = Path("/System/Library/Fonts/Supplemental/Ayuthaya.ttf")
    if not font_path.exists():
        pytest.skip("macOS Ayuthaya.ttf not available in this environment")

    from fontTools.ttLib import TTFont

    model = load_default_model()
    tt = TTFont(str(font_path))
    try:
        cmap = tt.getBestCmap() or {}
        gs = tt.getGlyphSet()
        upm = float(tt["head"].unitsPerEm)
        hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}
        recs: list[dict[str, object]] = []
        for cp, gname in sorted(cmap.items()):
            if not (0x0E01 <= cp <= 0x0E5B):
                continue
            ch = chr(cp)
            if ch not in model.thai_classes:
                continue
            adv = float(hmtx[gname][0]) if gname in hmtx else 0.0
            rec = extract_glyph_record(gs, gname, upm, adv, extra={"char": ch})
            if rec is not None and not is_tofu_box(rec):
                recs.append(rec)
    finally:
        tt.close()

    assert len(recs) >= 70
    slant_k = estimate_font_slant(recs)
    y_base, y_cap = estimate_font_vertical_metrics(recs)
    correct = 0
    for rec in recs:
        fx = extract_calibrated_hybrid(
            rec,
            slant_k=slant_k,
            y_base=y_base,
            y_cap=y_cap,
            use_rel_y=True,
            use_raster=True,
        )
        ranked, _ = predict_ensemble(model, fx, fx)
        if ranked and ranked[0][0] == rec["char"]:
            correct += 1
    assert (correct / len(recs)) >= 0.90, f"Ayuthaya Top-1 too low: {correct}/{len(recs)}"


def test_tofu_and_ood_abstention() -> None:
    model = load_default_model()

    # Stage 0 tofu box (U+F71B solid rectangle)
    tofu_rec = _make_rect_rec(0.05, 0.0, 0.45, 0.55)
    assert is_tofu_box(tofu_rec)
    res_tofu = predict_with_abstention(model, [0.0] * model.dim, is_tofu=True)
    assert not res_tofu["accepted"]
    assert res_tofu["reason"] == "tofu_box"
    assert res_tofu["char"] is None
    assert res_tofu["top3"] == []

    # Out-of-distribution vector (zero / orthogonal to all prototypes)
    ood_vec = [0.0] * model.dim
    res_ood = predict_with_abstention(model, ood_vec)
    assert not res_ood["accepted"]
    assert res_ood["reason"] == "ood_low_sim"
    assert res_ood["char"] is None
    assert res_ood["max_sim"] < model.tau_sim
    assert len(res_ood["top3"]) == 3


def test_base_consonant_uniqueness_penalty_applied_once() -> None:
    model = load_default_model()
    assert "ก" in UNIQUE_BASE_CONSONANTS
    assert "\u0e0d" not in UNIQUE_BASE_CONSONANTS  # ญ excluded
    assert "\u0e10" not in UNIQUE_BASE_CONSONANTS  # ฐ excluded
    assert "\u0e48" not in UNIQUE_BASE_CONSONANTS  # combining mark excluded

    # Base consonant ก gets penalized exactly by uniq_penalty relative to unpenalized peer ratio.
    fx_ko = model.k_by_c["ก"][0]
    base_probs = dict(predict_ensemble(model, fx_ko)[0])
    pen_probs = dict(predict_ensemble(model, fx_ko, used_consonants={"ก"}, uniq_penalty=0.35)[0])
    other = next(c for c in model.classes if c != "ก" and base_probs[c] > 0.0)
    ratio_before = base_probs["ก"] / base_probs[other]
    ratio_after = pen_probs["ก"] / pen_probs[other]
    assert math.isclose(ratio_after, ratio_before * 0.35, rel_tol=1e-6)

    # ญ, ฐ, and combining marks are NOT penalized even if listed in used_consonants.
    for exempt in ("\u0e0d", "\u0e10", "\u0e34"):
        fx_ex = model.k_by_c[exempt][0]
        b = dict(predict_ensemble(model, fx_ex)[0])
        p = dict(predict_ensemble(model, fx_ex, used_consonants={exempt}, uniq_penalty=0.35)[0])
        assert math.isclose(b[exempt], p[exempt], rel_tol=1e-9)


def test_nearest_k3_mllr_excludes_self_and_returns_used_consonants() -> None:
    model = load_default_model()
    ko_p = model.k_by_c["ก"][0]
    shift = [0.02 if i == 0 else 0.0 for i in range(model.dim)]
    clean_items = [
        (f"k{i}", "ก", l2_norm([a + b for a, b in zip(ko_p, shift)]))
        for i in range(6)
    ]
    delta, used = compute_nearest_k3_mllr(clean_items, "k0", model.k_by_c)
    assert delta is not None
    assert len(delta) == model.dim
    assert "ก" in used


def test_hungarian_and_type1_cff_solver() -> None:
    scores = [
        [10.0, 2.0, 1.0],
        [3.0, 9.0, 4.0],
    ]
    assert hungarian_max_weight(scores) == [0, 1]

    model = load_default_model()
    recs = [
        _make_rect_rec(0.0, 0.0, 0.4, 0.5),  # spacing
        _make_rect_rec(0.0, 0.0, 0.4, 0.5),  # spacing
        _make_rect_rec(0.0, 0.5, 0.2, 0.7),  # combining (rel_y0 = 1.0 > 0.72)
    ]
    feats = [model.k_by_c["ก"][0], model.k_by_c["ข"][0], model.k_by_c["\u0e48"][0]]
    solved = solve_type1_cff_hungarian(model, recs, feats, y_base=0.0, y_cap=0.5)
    assert len(solved) == 3
    assert solved[0][0] == "ก"
    assert solved[1][0] == "ข"
    assert solved[2][0] == "\u0e48"


def test_symmetric_run_script_prior_gate() -> None:
    assert run_script_prior(["Page 12 of 40"]) == "latin_num"
    assert run_script_prior(["พระพุทธเจ้าตรัสว่า"]) == "thai"
    assert run_script_prior([]) == "unknown"

    # Non-Thai Top-5 mass > 0.05 in Latin context -> suppress.
    mixed_ranked = [("๐", 0.70), ("0", 0.25), ("O", 0.05)]
    assert should_suppress_by_run_script(mixed_ranked, ["2024-01-"])
    # Same distribution in Thai context -> NEVER suppress.
    assert not should_suppress_by_run_script(mixed_ranked, ["พุทธศักราช ๒๕"])
    # Low non-Thai mass <= 0.05 even in Latin context -> NEVER suppress.
    thai_conf = [("ก", 0.96), ("ข", 0.02), ("0", 0.02)]
    assert not should_suppress_by_run_script(thai_conf, ["Page 12"])


def test_orthographic_pali_safety_and_lakkhangyao_invariant() -> None:
    # Genuine Pali phinthu (ฺ U+0E3A) after consonant must NOT be penalized or flipped.
    assert orthographic_bonus("พุท", "\u0e3a", "ธ") >= 0.0
    pali_phinthu = [("\u0e3a", 0.60), ("\u0e38", 0.35), ("\u0e39", 0.05)]
    assert choose_orthographic_candidate(pali_phinthu, [("พุท", "ธ")]) == "\u0e3a"

    # Genuine Pali final nikhahit (ํ U+0E4D) after consonant must NOT be penalized or flipped.
    assert orthographic_bonus("ธมฺม", "\u0e4d", " ") >= 0.0
    pali_nikhahit = [("\u0e4d", 0.55), ("\u0e34", 0.40), ("\u0e35", 0.05)]
    assert choose_orthographic_candidate(pali_nikhahit, [("ธมฺม", " ")]) == "\u0e4d"

    # Decomposed Sara Am with intracluster space before combining mark picks ํ.
    decomp_am = [("\u0e34", 0.50), ("\u0e4d", 0.45), ("\u0e35", 0.05)]
    assert choose_orthographic_candidate(decomp_am, [("ท ", "า")]) == "\u0e4d"

    # Hard invariant: ๅ outside ฤ/ฦ resolves to า even at high margin.
    lakkhang = [("\u0e45", 0.95), ("\u0e32", 0.04), ("\u0e27", 0.01)]
    assert choose_orthographic_candidate(lakkhang, [("ก", "ร")]) == "\u0e32"
    # After ฤ, keep ๅ.
    assert choose_orthographic_candidate(lakkhang, [("ฤ", "ษี")]) == "\u0e45"
