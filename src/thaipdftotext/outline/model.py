"""Pure-Python stdlib Stage 2-4 outline model loader and inference engine."""

from __future__ import annotations

import functools
import importlib.resources
import json
import math
import struct
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from thaipdftotext.outline.features import _dot, is_geom_combining, l2_norm

MODEL_FILENAME = "model_tier12_k3_int8.bin"
MODEL_MAGIC = b"THOL1\x00\x00\x00"

DEFAULT_TAU_SIM = 0.76
DEFAULT_UNIQ_PENALTY = 0.35
DEFAULT_GAMMA = 18.0

THAI_CONSONANTS = frozenset(chr(cp) for cp in range(0x0E01, 0x0E2F))
# Base consonants that normally do NOT have positional/GSUB glyph duplicates (excludes ญ/ฐ and combining marks).
UNIQUE_BASE_CONSONANTS = frozenset(
    ch for cp in range(0x0E01, 0x0E2F) if (ch := chr(cp)) not in ("\u0e0d", "\u0e10")
)

ABOVE_VOWELS = frozenset("\u0e31\u0e34\u0e35\u0e36\u0e37\u0e47\u0e4d")
BELOW_VOWELS = frozenset("\u0e38\u0e39\u0e3a")
TONE_MARKS = frozenset("\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4e")
ALL_COMB = ABOVE_VOWELS | BELOW_VOWELS | TONE_MARKS
LEADING_VOWELS = frozenset("\u0e40\u0e41\u0e42\u0e43\u0e44")


def is_thai_char(ch: str) -> bool:
    """Return True if ch is a single Thai Unicode character in U+0E01-U+0E5B."""
    return len(ch) == 1 and 0x0E01 <= ord(ch) <= 0x0E5B


@dataclass(frozen=True)
class OutlineModel:
    """Unpacked Stage 2-3 K=3 RBF + MLP ensemble loaded from per-row symmetric int8 weights."""

    name: str
    dim: int
    hidden: int
    classes: tuple[str, ...]
    thai_classes: tuple[str, ...]
    p_chars: tuple[str, ...]
    k_by_c: dict[str, list[list[float]]]
    mean_x: list[float]
    std_x: list[float]
    protos: list[list[float]]
    W1: list[list[float]]
    b1: list[float]
    W2: list[list[float]]
    b2: list[float]
    gamma: float = DEFAULT_GAMMA
    tau_sim: float = DEFAULT_TAU_SIM
    uniq_penalty: float = DEFAULT_UNIQ_PENALTY
    n_train: int = 0
    losses: tuple[float, ...] = ()


def _unpack_matrix_int8(
    buf: memoryview,
    offset: int,
    n_rows: int,
    n_cols: int,
) -> tuple[list[list[float]], int]:
    scale_bytes = n_rows * 4
    scales = struct.unpack_from(f"<{n_rows}f", buf, offset)
    offset += scale_bytes
    q_bytes = buf[offset : offset + n_rows * n_cols]
    offset += n_rows * n_cols
    mat: list[list[float]] = []
    for r in range(n_rows):
        sc = scales[r]
        start = r * n_cols
        row_raw = struct.unpack_from(f"<{n_cols}b", q_bytes, start)
        mat.append([v * sc for v in row_raw])
    return mat, offset


def load_model_bytes(data: bytes) -> OutlineModel:
    """Parse and dequantize a packed THOL1 per-row symmetric int8 model buffer."""
    if len(data) < 12 or data[:8] != MODEL_MAGIC:
        raise ValueError("Invalid outline model header (expected THOL1 magic)")
    (meta_len,) = struct.unpack_from("<I", data, 8)
    meta_end = 12 + meta_len
    if meta_end > len(data):
        raise ValueError("Truncated outline model metadata")
    meta = json.loads(data[12:meta_end].decode("utf-8"))

    dim = int(meta["dim"])
    hidden = int(meta["hidden"])
    n_classes = int(meta["n_classes"])
    n_protos = int(meta["n_protos"])
    classes = tuple(str(c) for c in meta["classes"])
    p_chars = tuple(str(c) for c in meta["p_chars"])

    mv = memoryview(data)
    off = meta_end

    mean_x = list(struct.unpack_from(f"<{dim}f", mv, off))
    off += dim * 4
    std_x = list(struct.unpack_from(f"<{dim}f", mv, off))
    off += dim * 4
    b1 = list(struct.unpack_from(f"<{hidden}f", mv, off))
    off += hidden * 4
    b2 = list(struct.unpack_from(f"<{n_classes}f", mv, off))
    off += n_classes * 4

    protos, off = _unpack_matrix_int8(mv, off, n_protos, dim)
    W1, off = _unpack_matrix_int8(mv, off, hidden, dim)
    W2, off = _unpack_matrix_int8(mv, off, n_classes, hidden)

    if off != len(data):
        raise ValueError(f"Outline model byte length mismatch: parsed {off}, got {len(data)}")

    k_by_c: dict[str, list[list[float]]] = defaultdict(list)
    for px, ch in zip(protos, p_chars):
        k_by_c[ch].append(px)

    return OutlineModel(
        name=str(meta.get("name", "Tier1+2_All_203f")),
        dim=dim,
        hidden=hidden,
        classes=classes,
        thai_classes=tuple(sorted(c for c in classes if is_thai_char(c))),
        p_chars=p_chars,
        k_by_c=dict(k_by_c),
        mean_x=mean_x,
        std_x=std_x,
        protos=protos,
        W1=W1,
        W2=W2,
        b1=b1,
        b2=b2,
        gamma=float(meta.get("gamma", DEFAULT_GAMMA)),
        tau_sim=float(meta.get("tau_sim", DEFAULT_TAU_SIM)),
        uniq_penalty=float(meta.get("uniq_penalty", DEFAULT_UNIQ_PENALTY)),
        n_train=int(meta.get("n_train", 0)),
        losses=tuple(float(v) for v in meta.get("losses", ())),
    )


def load_model(path: Path | str) -> OutlineModel:
    """Load an outline model binary from a filesystem path."""
    return load_model_bytes(Path(path).read_bytes())


@functools.lru_cache(maxsize=1)
def load_default_model() -> OutlineModel:
    """Load the packaged Tier 1+2 K=3 int8 outline model via importlib.resources."""
    res = importlib.resources.files("thaipdftotext.outline").joinpath(MODEL_FILENAME)
    return load_model_bytes(res.read_bytes())


def apply_standardizer(x: list[float], mean_x: list[float], std_x: list[float]) -> list[float]:
    return [(v - m) / s for v, m, s in zip(x, mean_x, std_x)]


def rbf_probs(
    fx: list[float],
    protos: list[list[float]],
    p_chars: tuple[str, ...] | list[str],
    *,
    gamma: float = DEFAULT_GAMMA,
) -> tuple[dict[str, float], float]:
    """Compute K-prototype RBF softmax distribution and maximum cosine similarity."""
    by_c: dict[str, float] = defaultdict(float)
    max_sim = -1.0
    for px, ch in zip(protos, p_chars):
        s = _dot(fx, px)
        max_sim = max(max_sim, s)
        by_c[ch] += math.exp(gamma * (s - 1.0))
    tot = sum(by_c.values()) + 1e-12
    return {ch: v / tot for ch, v in by_c.items()}, max_sim


def predict_mlp(
    x_std: list[float],
    W1: list[list[float]],
    b1: list[float],
    W2: list[list[float]],
    b2: list[float],
    classes: tuple[str, ...] | list[str],
) -> list[tuple[str, float]]:
    """Pure-Python 2-layer ReLU MLP inference using stdlib math.sumprod (with Py 3.10/3.11 fallback)."""
    h_act = [v if (v := _dot(w, x_std) + b) > 0.0 else 0.0 for w, b in zip(W1, b1)]
    logits = [_dot(w, h_act) + b for w, b in zip(W2, b2)]
    m = max(logits)
    exps = [math.exp(v - m) for v in logits]
    inv_s = 1.0 / sum(exps)
    scored = [(classes[c], exps[c] * inv_s) for c in range(len(classes))]
    scored.sort(key=lambda t: t[1], reverse=True)
    return scored


def predict_ensemble(
    model: OutlineModel,
    fx_rbf: list[float],
    fx_mlp: list[float] | None = None,
    *,
    used_consonants: set[str] | None = None,
    uniq_penalty: float | None = None,
) -> tuple[list[tuple[str, float]], float]:
    """Stage 2 (+ optional Stage 3 single base-consonant uniqueness prior) ensemble prediction.

    Returns (ranked_candidates, max_sim). Callers apply the OOD gate ``max_sim >= tau_sim``
    (default 0.76) for abstention while keeping Top-3 candidates for diagnostics.
    """
    if fx_mlp is None:
        fx_mlp = fx_rbf
    penalty = model.uniq_penalty if uniq_penalty is None else uniq_penalty
    pr, max_sim = rbf_probs(fx_rbf, model.protos, model.p_chars, gamma=model.gamma)
    pm = dict(
        predict_mlp(
            apply_standardizer(fx_mlp, model.mean_x, model.std_x),
            model.W1,
            model.b1,
            model.W2,
            model.b2,
            model.classes,
        )
    )

    comb: list[tuple[str, float]] = []
    tot = 0.0
    for c in model.classes:
        p = 0.50 * pr.get(c, 0.0) + 0.50 * pm.get(c, 0.0)
        if used_consonants and c in used_consonants and c in UNIQUE_BASE_CONSONANTS:
            p *= penalty
        comb.append((c, p))
        tot += p
    if tot > 0.0:
        inv_t = 1.0 / tot
        comb = [(c, p * inv_t) for c, p in comb]
    comb.sort(key=lambda t: t[1], reverse=True)
    return comb, max_sim


def predict_with_abstention(
    model: OutlineModel,
    fx_rbf: list[float],
    fx_mlp: list[float] | None = None,
    *,
    used_consonants: set[str] | None = None,
    uniq_penalty: float | None = None,
    tau_sim: float | None = None,
    is_tofu: bool = False,
) -> dict[str, Any]:
    """Stage 2/3 prediction with explicit Stage 0 tofu & ``max_sim >= 0.76`` OOD abstention."""
    gate = model.tau_sim if tau_sim is None else tau_sim
    if is_tofu:
        return {"accepted": False, "char": None, "reason": "tofu_box", "max_sim": 0.0, "top3": []}
    ranked, max_sim = predict_ensemble(
        model,
        fx_rbf,
        fx_mlp,
        used_consonants=used_consonants,
        uniq_penalty=uniq_penalty,
    )
    accepted = max_sim >= gate
    return {
        "accepted": accepted,
        "char": ranked[0][0] if accepted and ranked else None,
        "reason": "accepted" if accepted else "ood_low_sim",
        "max_sim": max_sim,
        "top3": ranked[:3],
    }


def compute_nearest_k3_mllr(
    clean_items: list[tuple[str, str, list[float]]],
    exclude_key: str | None,
    k_by_c: dict[str, list[list[float]]],
    *,
    shrink_lambda: float = 12.0,
) -> tuple[list[float] | None, set[str]]:
    """Nearest-K-prototype MLLR feature bias shift + claimed base consonants (strict LOO)."""
    used_cons: set[str] = set()
    kept: list[tuple[str, list[float]]] = []
    for key, ch, fx in clean_items:
        if exclude_key is not None and key == exclude_key:
            continue
        kept.append((ch, fx))
        if ch in UNIQUE_BASE_CONSONANTS:
            used_cons.add(ch)
    if not kept:
        return None, used_cons
    d = len(kept[0][1])
    delta = [0.0] * d
    cnt = 0
    for ch, fx in kept:
        refs = k_by_c.get(ch)
        if not refs:
            continue
        best_ref = max(refs, key=lambda p: _dot(fx, p))
        for j in range(d):
            delta[j] += fx[j] - best_ref[j]
        cnt += 1
    if cnt < 5:
        return None, used_cons
    alpha = 0.65 * (cnt / (cnt + shrink_lambda))
    scale = alpha / cnt
    return [v * scale for v in delta], used_cons


def apply_mllr_shift(fx: list[float], delta: list[float] | None) -> list[float]:
    """Subtract an estimated MLLR bias shift and L2-normalize."""
    if delta is None:
        return fx
    return l2_norm([a - b for a, b in zip(fx, delta)])


def hungarian_max_weight(score_matrix: list[list[float]]) -> list[int]:
    """Pure-Python exact Hungarian algorithm for rectangular maximization (n_rows <= n_cols)."""
    n = len(score_matrix)
    if n == 0:
        return []
    m = len(score_matrix[0])
    if n > m:
        raise ValueError(f"Hungarian requires n_rows <= n_cols (got {n} > {m})")
    mx = max(max(row) for row in score_matrix)
    a = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n):
        for j in range(m):
            a[i + 1][j + 1] = mx - score_matrix[i][j]

    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)

    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = a[i0][j] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    ans = [-1] * n
    for j in range(1, m + 1):
        if p[j] > 0:
            ans[p[j] - 1] = j - 1
    return ans


def solve_type1_cff_hungarian(
    model: OutlineModel,
    recs: list[dict[str, Any]],
    features: list[list[float]],
    y_base: float,
    y_cap: float,
) -> list[tuple[str, float, list[tuple[str, float]]]]:
    """Geometric-partitioned /Type1 CFF whole-font solver.

    Partitions glyphs via ``is_geom_combining(rec, y_base, y_cap)``. Combining marks
    take their argmax prediction; spacing glyphs are globally assigned 1-to-1 to Thai
    spacing columns plus duplicate ``ญ``/``ฐ`` columns for descender-less alternates.
    """
    spacing_cols = sorted(c for c in model.thai_classes if c not in ALL_COMB) + ["\u0e0d", "\u0e10"]
    ranked_all: list[list[tuple[str, float]]] = []
    max_sims: list[float] = []
    probs_all: list[dict[str, float]] = []

    for fx in features:
        ranked, ms = predict_ensemble(model, fx, fx)
        ranked_all.append(ranked)
        max_sims.append(ms)
        probs_all.append(dict(ranked))

    spacing_idxs = [i for i, r in enumerate(recs) if not is_geom_combining(r, y_base, y_cap)]
    spacing_set = set(spacing_idxs)
    results: list[tuple[str, float, list[tuple[str, float]]]] = []
    for i in range(len(recs)):
        if i not in spacing_set:
            # Geometrically combining marks (above/below baseline) must map to Thai combining
            # marks rather than spacing ASCII lookalikes like "'" or "·".
            comb_ranked = [(c, p) for c, p in ranked_all[i] if c in ALL_COMB]
            if comb_ranked:
                total = sum(p for _, p in comb_ranked)
                if total > 0.0:
                    inv = 1.0 / total
                    comb_norm = [(c, p * inv) for c, p in comb_ranked[:3]]
                else:
                    comb_norm = comb_ranked[:3]
                results.append((comb_norm[0][0], max_sims[i], comb_norm))
                continue
        results.append((ranked_all[i][0][0], max_sims[i], ranked_all[i][:3]))
    if spacing_idxs and len(spacing_idxs) <= len(spacing_cols):
        mat = [[math.log(max(probs_all[i].get(c, 1e-9), 1e-9)) for c in spacing_cols] for i in spacing_idxs]
        assigned = hungarian_max_weight(mat)
        for row_i, col_j in enumerate(assigned):
            orig_i = spacing_idxs[row_i]
            results[orig_i] = (spacing_cols[col_j], max_sims[orig_i], ranked_all[orig_i][:3])
    return results


def run_script_prior(ctx_list: list[str], fallback_char: str = "") -> str:
    """Estimate surrounding run script ('latin_num', 'thai', 'mixed', or 'unknown')."""
    del fallback_char
    if not ctx_list:
        return "unknown"
    ascii_alnum = 0
    thai_cnt = 0
    for ctx in ctx_list:
        for ch in ctx:
            if is_thai_char(ch):
                thai_cnt += 1
            elif ch.isascii() and ch.isalnum():
                ascii_alnum += 1
    tot = ascii_alnum + thai_cnt
    if tot == 0:
        return "unknown"
    if ascii_alnum / tot >= 0.45:
        return "latin_num"
    if thai_cnt / tot >= 0.75:
        return "thai"
    return "mixed"


def should_suppress_by_run_script(
    ranked: list[tuple[str, float]],
    ctx_list: list[str],
    fallback_char: str = "",
) -> bool:
    """Symmetric context-conditioned RunScript gate (never unconditional).

    Suppresses a Thai outline match only when surrounding text is Latin/numeric AND
    non-Thai probability mass in the Top-5 exceeds 0.05.
    """
    sh = run_script_prior(ctx_list, fallback_char)
    nt5 = sum(p for c, p in ranked[:5] if not is_thai_char(c))
    return sh == "latin_num" and nt5 > 0.05


def strip_intracluster_spaces(left: str, cand: str) -> str:
    """Strip fake TJ/cursor-move trailing spaces immediately preceding a combining mark."""
    if cand in ALL_COMB:
        return left.rstrip(" \t")
    return left


def orthographic_bonus(left: str, cand: str, right: str) -> float:
    """0-KB deterministic Thai orthographic rules (Pali-safe: never penalizes ฺ or final ํ)."""
    left_clean = strip_intracluster_spaces(left, cand)
    prev1 = left_clean[-1] if left_clean else " "
    next1 = right[0] if right else " "
    next2 = right[1] if len(right) > 1 else " "
    bonus = 0.0

    # Rule 1: Lakkhangyao ๅ (U+0E45) ONLY occurs immediately after ฤ or ฦ.
    if cand == "\u0e45":
        bonus += 3.5 if prev1 in ("\u0e24", "\u0e26") else -5.0
    elif cand == "\u0e32" and prev1 in ("\u0e24", "\u0e26"):
        bonus -= 2.0

    # Rule 2: Decomposed Sara Am: ํ + [tone?] + า is overwhelmingly nikhahit (ํ).
    if next1 == "\u0e32" or (next1 in TONE_MARKS and next2 == "\u0e32"):
        if cand == "\u0e4d":
            bonus += 3.5
        elif cand in ("\u0e31", "\u0e34", "\u0e35", "\u0e36", "\u0e37", "\u0e47"):
            bonus -= 2.5

    # Rule 3: Combining mark cluster legality.
    if cand in ALL_COMB:
        if prev1 in (" ", "\n", "\t") or prev1 in LEADING_VOWELS:
            bonus -= 4.0
        if cand in ABOVE_VOWELS and prev1 in ABOVE_VOWELS:
            bonus -= 4.0
        if cand in BELOW_VOWELS and prev1 in BELOW_VOWELS:
            bonus -= 4.0
        if cand in TONE_MARKS and prev1 in (ABOVE_VOWELS | BELOW_VOWELS):
            bonus += 1.0
        if cand == "\u0e47" and prev1 in ALL_COMB:
            bonus -= 3.0
    elif cand == "\u0e58" and prev1 in THAI_CONSONANTS and next1 in THAI_CONSONANTS:
        bonus -= 2.0

    return bonus


def choose_orthographic_candidate(
    ranked: list[tuple[str, float]],
    ctxs: list[tuple[str, str]],
    *,
    margin_gate: float = 0.45,
    top_k: int = 3,
    weight: float = 0.75,
) -> str:
    """0-KB Stage 4 tie-breaking among Top-3 outline candidates (Pali-safe)."""
    if not ranked:
        raise ValueError("ranked candidates must not be empty")
    pred_base = ranked[0][0]
    if not ctxs or len(ranked) == 1:
        return pred_base

    # Hard script invariant: U+0E45 (ๅ) only occurs immediately after ฤ/ฦ.
    if pred_base == "\u0e45":
        top3_chars = [c for c, _ in ranked[:3]]
        if "\u0e32" in top3_chars and not any(
            strip_intracluster_spaces(left, "\u0e45")[-1:] in ("\u0e24", "\u0e26")
            for left, _ in ctxs
        ):
            return "\u0e32"

    margin = ranked[0][1] - ranked[1][1]
    if margin >= margin_gate:
        return pred_base

    best_c = pred_base
    best_s = -1e18
    for c, prob in ranked[:top_k]:
        ob = sum(orthographic_bonus(left, c, right) for left, right in ctxs) / len(ctxs)
        total_s = math.log(max(prob, 1e-9)) + weight * ob
        if total_s > best_s:
            best_s = total_s
            best_c = c
    return best_c
