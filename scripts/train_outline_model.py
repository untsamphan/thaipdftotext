#!/usr/bin/env python3
"""Offline trainer for the packaged Tier 1 + Tier 2 K=3 int8 hybrid outline model.

Reads .tmp/font_bank/manifest.json, enforces the hard blocklist assertion, uses
swap-safe GSUB harvesting (keeping PUA U+E000-U+F8FF targets allowed), deduplicates
SIPA against Sarabun at cos > 0.995, trains K=3 prototypes + 557->256->190 MLP
(reusing .tmp/outline_research/trainer.py when available), and exports a packed
per-row symmetric int8 binary artifact.
"""

from __future__ import annotations

import argparse
import json
import pickle
import re
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from thaipdftotext.outline.extract import extract_glyph_record
from thaipdftotext.outline.features import (
    _dot,
    estimate_font_slant,
    estimate_font_vertical_metrics,
    extract_calibrated_hybrid,
    is_tofu_box,
    l2_norm,
)

MODEL_MAGIC = b"THOL1\x00\x00\x00"
NON_THAI_PUNCT_CPS = [
    0x00A0, 0x00A9, 0x00AE, 0x00B0, 0x00B1, 0x00B7, 0x00D7, 0x00F7,
    0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026,
]
NON_THAI_CPS = list(range(0x21, 0x7F)) + NON_THAI_PUNCT_CPS
LATIN_CAP_CHARS = frozenset("0123456789ABCDEFGHIKLMNOPRSTUVWXYZ")

BLOCKLIST_SUBSTRINGS = (
    "angsana",
    "cordia",
    "browallia",
    "dillenia",
    "eucrosia",
    "freesia",
    "irisupc",
    "jasmine",
    "kodchiang",
    "lilyupc",
    "leelawadee",
    "tahoma",
    "jindara",
    "chulabhorn",
    "upcm",
    "tepc",
)

_UNI_THAI_TAG_RE = re.compile(r"(?:^|[._-])u(?:ni)?(0e[0-9a-f]{2})(?:$|[._-])", re.IGNORECASE)


def is_thai_cp(cp: int) -> bool:
    return 0x0E01 <= cp <= 0x0E5B


def is_thai_char(ch: str) -> bool:
    return len(ch) == 1 and 0x0E01 <= ord(ch) <= 0x0E5B


def is_blocklisted(text: str) -> bool:
    norm = re.sub(r"[^a-z0-9]", "", text.lower())
    if any(b in norm for b in BLOCKLIST_SUBSTRINGS):
        return True
    return bool(norm.startswith(("db", "psl")) and len(norm) > 3)


def assert_no_blocklisted_faces(manifest: dict[str, Any]) -> None:
    """Fail immediately if any blocklisted family leaked into manifest.json."""
    for entry in manifest["accepted"]:
        checks = [
            entry.get("family", ""),
            entry.get("family_name", ""),
            Path(entry.get("path", "")).name,
        ]
        for s in checks:
            if is_blocklisted(s):
                raise RuntimeError(f"Blocklisted font detected in manifest: {entry}")


def _glyph_thai_tag_matches(gname: str, expected_cp: int) -> bool:
    m = _UNI_THAI_TAG_RE.search(gname)
    if not m:
        return True
    return int(m.group(1), 16) == expected_cp


def collect_clean_thai_gsub_graph(
    tt: TTFont,
    rev_all_cmap: set[str],
    rev_thai: dict[str, int],
) -> dict[str, set[str]]:
    """Build directed GSUB 1-to-1 alternate graph while rejecting mark-reordering swap subtables."""
    graph: dict[str, set[str]] = defaultdict(set)
    if "GSUB" not in tt or not tt["GSUB"].table.LookupList:
        return graph
    for lkp in tt["GSUB"].table.LookupList.Lookup:
        lt = lkp.LookupType
        for sub in lkp.SubTable:
            at = sub.ExtensionLookupType if lt == 7 else lt
            act = sub.ExtSubTable if lt == 7 else sub
            if at == 1 and hasattr(act, "mapping"):
                mp = act.mapping
                # Reject entire contextual mark-reordering swap subtable
                if any(s in rev_thai and d in rev_thai and s != d for s, d in mp.items()):
                    continue
                if any(mp.get(d) == s and s != d for s, d in mp.items()):
                    continue
                for src, dst in mp.items():
                    if not isinstance(dst, str) or src == dst or dst in rev_all_cmap:
                        continue
                    if src in rev_thai and not _glyph_thai_tag_matches(dst, rev_thai[src]):
                        continue
                    graph[src].add(dst)
            elif at == 3 and hasattr(act, "alternates"):
                for src, dsts in act.alternates.items():
                    for dst in dsts:
                        if not isinstance(dst, str) or src == dst or dst in rev_all_cmap:
                            continue
                        if src in rev_thai and not _glyph_thai_tag_matches(dst, rev_thai[src]):
                            continue
                        graph[src].add(dst)
    return graph


def _reachable_clean(
    graph: dict[str, set[str]],
    start: str,
    rev_all_cmap: set[str],
    src_cp: int,
    max_depth: int = 3,
) -> set[str]:
    seen: set[str] = set()
    frontier = {start}
    for _ in range(max_depth):
        nxt: set[str] = set()
        for g in frontier:
            for dst in graph.get(g, ()):
                if (
                    dst != start
                    and dst not in rev_all_cmap
                    and dst not in seen
                    and _glyph_thai_tag_matches(dst, src_cp)
                ):
                    seen.add(dst)
                    nxt.add(dst)
        if not nxt:
            break
        frontier = nxt
    return seen


def calibrate_latin_metrics(recs: list[dict[str, Any]]) -> tuple[float, float]:
    caps = [r for r in recs if r.get("char") in LATIN_CAP_CHARS]
    if len(caps) < 5:
        return 0.0, 0.52
    y0s = sorted(r["bbox"][1] for r in caps)
    hs = sorted(r["bbox"][3] - r["bbox"][1] for r in caps)
    yb = y0s[len(y0s) // 2]
    yc = max(hs[len(hs) // 2] * 0.78, 0.25)
    return yb, yc


def extract_font_bank_features(manifest: dict[str, Any], bank_root: Path) -> dict[str, Any]:
    """Extract, calibrate, and deduplicate (SIPA vs Sarabun at cos > 0.995) features."""
    tier1_items: list[dict[str, Any]] = []
    tier2_tlwg_items: list[dict[str, Any]] = []
    tier2_sipa_raw: list[dict[str, Any]] = []
    tier2_js_items: list[dict[str, Any]] = []
    sarabun_by_char: dict[str, list[list[float]]] = defaultdict(list)
    stats: Counter[str] = Counter()

    for entry in manifest["accepted"]:
        tier = entry["tier"]
        grp = entry["group"]
        fam = entry["family"]
        fpath = bank_root / entry["path"]
        face_id = f"{tier}:{grp}:{fam}:{entry['slot']}"

        if grp == "ood_symbols":
            continue

        tt = TTFont(fpath)
        upm = float(tt["head"].unitsPerEm)
        gset = tt.getGlyphSet()
        hmtx = tt["hmtx"].metrics
        cmap = tt.getBestCmap() or {}

        is_thai_face = grp.startswith("thai/") or grp in ("tlwg", "sipa", "js")
        face_thai: list[dict[str, Any]] = []
        face_latin: list[dict[str, Any]] = []

        if is_thai_face:
            # Keep PUA U+E000-U+F8FF targets allowed for .descless/.low alternates
            rev_all_cmap: set[str] = {gn for cp, gn in cmap.items() if not (0xE000 <= cp <= 0xF8FF)}
            rev_thai: dict[str, int] = {}
            for cp, gn in sorted(cmap.items()):
                if is_thai_cp(cp):
                    rev_thai[gn] = cp
                    adv = float(hmtx.get(gn, (0, 0))[0])
                    rec = extract_glyph_record(
                        gset, gn, upm, adv,
                        extra={"face_id": face_id, "family": fam, "char": chr(cp), "source": f"{tier}_{grp}_base"},
                    )
                    if rec and not is_tofu_box(rec):
                        face_thai.append(rec)
                        stats[f"{tier}_{grp}_base"] += 1

            gsub_graph = collect_clean_thai_gsub_graph(tt, rev_all_cmap, rev_thai)
            seen_gsub: set[tuple[str, str]] = set()
            for src_gn, cp in rev_thai.items():
                ch = chr(cp)
                for dst_gn in sorted(_reachable_clean(gsub_graph, src_gn, rev_all_cmap, cp, max_depth=3)):
                    if dst_gn in rev_all_cmap or (ch, dst_gn) in seen_gsub:
                        continue
                    seen_gsub.add((ch, dst_gn))
                    adv = float(hmtx.get(dst_gn, (0, 0))[0])
                    rec = extract_glyph_record(
                        gset, dst_gn, upm, adv,
                        extra={"face_id": face_id, "family": fam, "char": ch, "source": f"{tier}_{grp}_gsub"},
                    )
                    if rec and not is_tofu_box(rec):
                        face_thai.append(rec)
                        stats[f"{tier}_{grp}_gsub"] += 1

            for cp in NON_THAI_CPS:
                gn = cmap.get(cp)
                if not gn or "thai" in gn.lower():
                    continue
                adv = float(hmtx.get(gn, (0, 0))[0])
                rec = extract_glyph_record(
                    gset, gn, upm, adv,
                    extra={"face_id": face_id, "family": fam, "char": chr(cp), "source": f"{tier}_{grp}_ascii"},
                )
                if rec and not is_tofu_box(rec):
                    face_latin.append(rec)
                    stats[f"{tier}_{grp}_ascii"] += 1
        else:
            for cp in NON_THAI_CPS:
                gn = cmap.get(cp)
                if not gn:
                    continue
                adv = float(hmtx.get(gn, (0, 0))[0])
                rec = extract_glyph_record(
                    gset, gn, upm, adv,
                    extra={"face_id": face_id, "family": fam, "char": chr(cp), "source": f"{tier}_{grp}_latin"},
                )
                if rec and not is_tofu_box(rec):
                    face_latin.append(rec)
                    stats[f"{tier}_{grp}_latin"] += 1

        tt.close()

        all_face_recs = face_thai + face_latin
        sk = estimate_font_slant(all_face_recs)
        yb, yc = estimate_font_vertical_metrics(face_thai) if face_thai else calibrate_latin_metrics(face_latin)

        for r in all_face_recs:
            fx = extract_calibrated_hybrid(r, slant_k=sk, y_base=yb, y_cap=yc, use_rel_y=True, use_raster=True)
            item = {
                "feat": fx,
                "char": r["char"],
                "face_id": face_id,
                "family": fam,
                "group": grp,
                "tier": tier,
                "source": r["source"],
            }
            if tier == "tier1":
                tier1_items.append(item)
                if fam == "sarabun":
                    sarabun_by_char[r["char"]].append(fx)
            elif grp == "tlwg":
                tier2_tlwg_items.append(item)
            elif grp == "sipa":
                tier2_sipa_raw.append(item)
            elif grp == "js":
                tier2_js_items.append(item)

    # Deduplicate Tier 2 SIPA against Tier 1 Sarabun at cos > 0.995
    tier2_sipa_kept: list[dict[str, Any]] = []
    sipa_deduped = 0
    for item in tier2_sipa_raw:
        refs = sarabun_by_char.get(item["char"])
        if refs and max(_dot(item["feat"], rx) for rx in refs) > 0.995:
            sipa_deduped += 1
        else:
            tier2_sipa_kept.append(item)

    return {
        "tier1": tier1_items,
        "tier2_tlwg": tier2_tlwg_items,
        "tier2_sipa": tier2_sipa_kept,
        "tier2_js": tier2_js_items,
        "sipa_raw_count": len(tier2_sipa_raw),
        "sipa_deduped": sipa_deduped,
        "stats": dict(stats),
    }


def fit_multi_prototypes(
    X: list[list[float]],
    chars: list[str],
    classes: list[str],
    *,
    k_thai: int = 3,
    k_latin: int = 3,
) -> tuple[list[list[float]], list[str]]:
    by_c: dict[str, list[list[float]]] = defaultdict(list)
    for x, c in zip(X, chars):
        by_c[c].append(x)
    protos: list[list[float]] = []
    p_chars: list[str] = []
    d = len(X[0])
    for c in classes:
        pts = by_c[c]
        k_req = k_thai if is_thai_char(c) else k_latin
        k = min(k_req, len(pts))
        if k == 1:
            protos.append(l2_norm([sum(p[j] for p in pts) for j in range(d)]))
            p_chars.append(c)
            continue
        centers = [pts[0]]
        for _ in range(1, k):
            best_p = max(pts, key=lambda p: min(1.0 - _dot(p, ct) for ct in centers))
            centers.append(best_p)
        for _ in range(10):
            groups: list[list[list[float]]] = [[] for _ in range(k)]
            for p in pts:
                bi = max(range(k), key=lambda ci: _dot(p, centers[ci]))
                groups[bi].append(p)
            new_centers = []
            for ci, g in enumerate(groups):
                if g:
                    new_centers.append(l2_norm([sum(p[j] for p in g) for j in range(d)]))
                else:
                    new_centers.append(centers[ci])
            centers = new_centers
        for ct in centers:
            protos.append(ct)
            p_chars.append(c)
    return protos, p_chars


def pack_matrix_int8(mat: list[list[float]]) -> bytes:
    """Pack matrix as per-row float32 scales followed by row-major signed int8 weights."""
    scales: list[float] = []
    q_bytes = bytearray()
    for row in mat:
        mx = max((abs(v) for v in row), default=0.0)
        scale = mx / 127.0 if mx > 1e-12 else 1.0
        inv_s = 1.0 / scale
        scales.append(scale)
        for v in row:
            q = round(v * inv_s)
            if q > 127:
                q = 127
            elif q < -127:
                q = -127
            q_bytes.append(q & 0xFF)
    return struct.pack(f"<{len(scales)}f", *scales) + bytes(q_bytes)


def export_model_bin(
    out_path: Path,
    *,
    name: str,
    classes: list[str],
    p_chars: list[str],
    mean_x: list[float],
    std_x: list[float],
    protos: list[list[float]],
    W1: list[list[float]],
    b1: list[float],
    W2: list[list[float]],
    b2: list[float],
    n_train: int,
    losses: list[float],
) -> int:
    dim = len(mean_x)
    hidden = len(b1)
    n_classes = len(classes)
    n_protos = len(protos)

    meta = {
        "version": 1,
        "name": name,
        "dim": dim,
        "hidden": hidden,
        "n_classes": n_classes,
        "n_protos": n_protos,
        "classes": classes,
        "p_chars": p_chars,
        "gamma": 18.0,
        "tau_sim": 0.76,
        "uniq_penalty": 0.35,
        "n_train": n_train,
        "losses": losses,
    }
    meta_bytes = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    parts = [
        MODEL_MAGIC,
        struct.pack("<I", len(meta_bytes)),
        meta_bytes,
        struct.pack(f"<{dim}f", *mean_x),
        struct.pack(f"<{dim}f", *std_x),
        struct.pack(f"<{hidden}f", *b1),
        struct.pack(f"<{n_classes}f", *b2),
        pack_matrix_int8(protos),
        pack_matrix_int8(W1),
        pack_matrix_int8(W2),
    ]
    payload = b"".join(parts)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(payload)
    return len(payload)


def _load_c_trainer(trainer_dir: Path) -> Any:
    if not (trainer_dir / "trainer.py").exists():
        raise RuntimeError(
            f"Offline C trainer not found at {trainer_dir / 'trainer.py'}. "
            "Ensure .tmp/outline_research/trainer.c and trainer.py are present."
        )
    sys.path.insert(0, str(trainer_dir))
    import trainer  # type: ignore[import-not-found]

    return trainer


def main() -> int:
    parser = argparse.ArgumentParser(description="Train and pack Tier1+2 K=3 int8 outline model.")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=REPO_ROOT / ".tmp" / "font_bank" / "manifest.json",
        help="Path to font bank manifest.json",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=REPO_ROOT / ".tmp" / "outline_research" / "font_bank_features.pkl",
        help="Optional pre-extracted feature cache pickle path",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Ignore feature cache and re-extract directly from font files",
    )
    parser.add_argument(
        "--trainer-dir",
        type=Path,
        default=REPO_ROOT / ".tmp" / "outline_research",
        help="Directory containing trainer.py / trainer.c",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "src" / "thaipdftotext" / "outline" / "model_tier12_k3_int8.bin",
        help="Output packed int8 binary path",
    )
    parser.add_argument("--epochs", type=int, default=55)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--hidden", type=int, default=256)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    t0 = time.perf_counter()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    assert_no_blocklisted_faces(manifest)
    bank_root = args.manifest.parent
    print(f"Manifest OK ({len(manifest['accepted'])} accepted faces, 0 blocklist violations)")

    if not args.no_cache and args.cache.exists():
        print(f"Loading cached features from {args.cache}")
        bank = pickle.load(args.cache.open("rb"))
    else:
        print(f"Extracting features from {bank_root} ...")
        bank = extract_font_bank_features(manifest, bank_root)

    items = bank["tier1"] + bank["tier2_tlwg"] + bank["tier2_sipa"] + bank["tier2_js"]
    X = [it["feat"] for it in items]
    chars = [it["char"] for it in items]
    classes = sorted(set(chars))
    c2i = {c: i for i, c in enumerate(classes)}
    y = [c2i[c] for c in chars]

    print(
        f"Training Tier1+2_All_203f: N={len(X):,} C={len(classes)} "
        f"(Thai={sum(is_thai_char(c) for c in classes)}, SIPA deduped={bank.get('sipa_deduped', 0)})"
    )
    t_km = time.perf_counter()
    protos, p_chars = fit_multi_prototypes(X, chars, classes, k_thai=3, k_latin=3)
    print(f"Fitted K=3 prototypes: {len(protos)} ({time.perf_counter() - t_km:.1f}s)")

    trainer = _load_c_trainer(args.trainer_dir)
    mean_x, std_x = trainer.fit_standardizer(X)
    X_std = [trainer.apply_standardizer(x, mean_x, std_x) for x in X]

    t_mlp = time.perf_counter()
    W1, b1, W2, b2, losses = trainer.train_mlp_fast(
        X_std,
        y,
        len(classes),
        hidden=args.hidden,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=0.0025,
        wd=1.2e-2,
        dropout=0.25,
        input_noise=0.05,
        seed=args.seed,
    )
    print(
        f"Trained MLP {len(X[0])}->{args.hidden}->{len(classes)} "
        f"loss {losses[0]:.4f}->{losses[-1]:.4f} ({time.perf_counter() - t_mlp:.1f}s)"
    )

    n_bytes = export_model_bin(
        args.output,
        name="Tier1+2_All_203f",
        classes=classes,
        p_chars=p_chars,
        mean_x=mean_x,
        std_x=std_x,
        protos=protos,
        W1=W1,
        b1=b1,
        W2=W2,
        b2=b2,
        n_train=len(X),
        losses=[round(losses[0], 4), round(losses[len(losses) // 2], 4), round(losses[-1], 4)],
    )
    print(
        f"Wrote {args.output} ({n_bytes:,} bytes / {n_bytes / 1024:.1f} KB) "
        f"in {time.perf_counter() - t0:.1f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
