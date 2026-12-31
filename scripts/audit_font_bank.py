#!/usr/bin/env python3
"""Audit downloaded Tier 1 + Tier 2 font bank, instantiate Variable Fonts,
apply max-4-face selection, verify Unicode cmap & blocklist, and audit GSUB/PUA.

Runs strictly offline (no network). Writes manifest.json and audit_report.md
under .tmp/font_bank/.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from fontTools.pens.areaPen import AreaPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from thaipdftotext.decode import PUA_TO_THAI

BANK_ROOT = Path(__file__).resolve().parent
TIER1_DIR = BANK_ROOT / "tier1"
TIER2_DIR = BANK_ROOT / "tier2"
INST_DIR = BANK_ROOT / "instantiated"
MANIFEST_PATH = BANK_ROOT / "manifest.json"
REPORT_PATH = BANK_ROOT / "audit_report.md"

FONT_EXTS = {".ttf", ".otf"}

THAI_87 = [c for c in range(0x0E01, 0x0E3B)] + [c for c in range(0x0E3F, 0x0E5C)]
ASCII_94 = list(range(0x21, 0x7F))
ABOVE_MARKS = {0x0E31, 0x0E34, 0x0E35, 0x0E36, 0x0E37, 0x0E47, 0x0E48, 0x0E49, 0x0E4A, 0x0E4B, 0x0E4C, 0x0E4D}
BELOW_MARKS = {0x0E38, 0x0E39, 0x0E3A}
DESCENDER_BASE = {0x0E0D, 0x0E10}  # ญ, ฐ
SAMPLE_CONSONANTS = [ord(ch) for ch in "กขคงจดตนบป"]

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


def _is_blocklisted(text: str) -> bool:
    norm = re.sub(r"[^a-z0-9]", "", text.lower())
    if any(b in norm for b in BLOCKLIST_SUBSTRINGS):
        return True
    return bool(norm.startswith(("db", "psl")) and len(norm) > 3)


def _get_name_strings(tt: TTFont) -> list[str]:
    out: list[str] = []
    if "name" not in tt:
        return out
    for rec in tt["name"].names:
        if rec.nameID in (1, 4, 6, 16):
            try:
                out.append(rec.toUnicode())
            except Exception:  # noqa: BLE001, S110
                pass
    return out


def _is_italic_face(tt: TTFont, path: Path) -> bool:
    stem = path.stem.lower()
    if "italic" in stem or "oblique" in stem:
        return True
    if "OS/2" in tt and (tt["OS/2"].fsSelection & 0x01):
        return True
    return bool("head" in tt and (tt["head"].macStyle & 0x02))


def _get_weight_class(tt: TTFont, path: Path) -> int:
    if "OS/2" in tt:
        return int(tt["OS/2"].usWeightClass)
    stem = path.stem.lower()
    if "light" in stem:
        return 300
    if "bold" in stem:
        return 700
    return 400


def _inst_if_variable(
    font_paths: list[Path],
    rel_group: Path,
) -> list[tuple[Path, bool]]:
    """Return list of (face_path, was_instantiated), instantiating VFs if no static regular/bold exists."""
    static_paths: list[Path] = []
    vf_paths: list[Path] = []
    for p in font_paths:
        # Skip non-standard widths for Inconsolata static files
        stem_low = p.stem.lower()
        if any(w in stem_low for w in ("condensed", "expanded", "ligconsolata")):
            continue
        try:
            with TTFont(p, lazy=True) as tt:
                if "fvar" in tt:
                    vf_paths.append(p)
                else:
                    static_paths.append(p)
        except Exception:  # noqa: BLE001, S112
            continue

    if static_paths:
        return [(p, False) for p in static_paths]

    out: list[tuple[Path, bool]] = []
    dst_dir = INST_DIR / rel_group
    dst_dir.mkdir(parents=True, exist_ok=True)
    for vf_path in vf_paths:
        try:
            with TTFont(vf_path) as tt:
                axes = {a.axisTag: a for a in tt["fvar"].axes}
                if "wght" not in axes:
                    out.append((vf_path, False))
                    continue
                wght_ax = axes["wght"]
                targets = sorted({
                    max(wght_ax.minValue, min(wght_ax.maxValue, float(w)))
                    for w in (300.0, 400.0, 700.0)
                })
                base_loc: dict[str, float] = {}
                if "wdth" in axes:
                    base_loc["wdth"] = max(axes["wdth"].minValue, min(axes["wdth"].maxValue, 100.0))
                if "opsz" in axes:
                    base_loc["opsz"] = max(axes["opsz"].minValue, min(axes["opsz"].maxValue, 14.0))

                for w in targets:
                    loc = dict(base_loc)
                    loc["wght"] = w
                    out_name = f"{vf_path.stem.split('[')[0]}_w{round(w)}.ttf"
                    out_path = dst_dir / out_name
                    if not out_path.exists():
                        inst_tt = instancer.instantiateVariableFont(tt, loc, inplace=False)
                        inst_tt.save(out_path)
                        inst_tt.close()
                    out.append((out_path, True))
        except Exception:  # noqa: BLE001, S112
            continue
    return out


def _select_up_to_4_faces(
    candidates: list[tuple[Path, bool]],
    is_ood_symbols: bool = False,
) -> list[tuple[Path, bool, str]]:
    """Select Light(300), Regular(400), Bold(700), Regular Italic (max 4)."""
    meta: list[tuple[Path, bool, int, bool]] = []
    for p, was_inst in candidates:
        try:
            with TTFont(p, lazy=True) as tt:
                w = _get_weight_class(tt, p)
                it = _is_italic_face(tt, p)
                meta.append((p, was_inst, w, it))
        except Exception:  # noqa: BLE001, S112
            continue

    selected: list[tuple[Path, bool, str]] = []
    used_paths: set[Path] = set()

    upright = [m for m in meta if not m[3]]
    italic = [m for m in meta if m[3]]

    # Regular (~400)
    reg_pool = [m for m in upright if 351 <= m[2] <= 550] or upright
    if reg_pool:
        best_reg = min(reg_pool, key=lambda m: (abs(m[2] - 400), m[0].name))
        selected.append((best_reg[0], best_reg[1], f"Regular({best_reg[2]})"))
        used_paths.add(best_reg[0])

    if not is_ood_symbols:
        # Light (<= 350)
        light_pool = [m for m in upright if m[2] <= 350 and m[0] not in used_paths]
        if light_pool:
            best_light = min(light_pool, key=lambda m: (abs(m[2] - 300), m[0].name))
            selected.append((best_light[0], best_light[1], f"Light({best_light[2]})"))
            used_paths.add(best_light[0])

    # Bold (>= 600)
    bold_pool = [m for m in upright if m[2] >= 600 and m[0] not in used_paths]
    if bold_pool:
        best_bold = min(bold_pool, key=lambda m: (abs(m[2] - 700), m[0].name))
        selected.append((best_bold[0], best_bold[1], f"Bold({best_bold[2]})"))
        used_paths.add(best_bold[0])

    if not is_ood_symbols:
        # Regular Italic (~400)
        it_pool = [m for m in italic if 351 <= m[2] <= 550] or italic
        if it_pool:
            best_it = min(it_pool, key=lambda m: (abs(m[2] - 400), m[0].name))
            selected.append((best_it[0], best_it[1], f"Italic({best_it[2]})"))
            used_paths.add(best_it[0])

    return selected[:4]


def _collect_gsub_1to1_graph(tt: TTFont) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = defaultdict(set)
    if "GSUB" not in tt or not tt["GSUB"].table.LookupList:
        return graph
    for lookup in tt["GSUB"].table.LookupList.Lookup:
        ltype = lookup.LookupType
        for sub in lookup.SubTable:
            actual = sub
            actual_type = ltype
            if ltype == 7:  # ExtensionSubst
                actual_type = sub.ExtensionLookupType
                actual = sub.ExtSubTable
            if actual_type == 1 and hasattr(actual, "mapping"):
                for src, dst in actual.mapping.items():
                    if src != dst:
                        graph[src].add(dst)
            elif actual_type == 3 and hasattr(actual, "alternates"):
                for src, dsts in actual.alternates.items():
                    for dst in dsts:
                        if src != dst:
                            graph[src].add(dst)
    return graph


def _reachable(graph: dict[str, set[str]], start: str, max_depth: int = 3) -> set[str]:
    seen: set[str] = set()
    frontier = {start}
    for _ in range(max_depth):
        nxt: set[str] = set()
        for g in frontier:
            for dst in graph.get(g, ()):
                if dst != start and dst not in seen:
                    seen.add(dst)
                    nxt.add(dst)
        if not nxt:
            break
        frontier = nxt
    return seen


def _audit_face(
    face_path: Path,
    was_instantiated: bool,
    slot: str,
    tier: str,
    group: str,
    family: str,
) -> dict[str, Any]:
    with TTFont(face_path) as tt:
        names = _get_name_strings(tt)
        if _is_blocklisted(face_path.name) or any(_is_blocklisted(n) for n in names):
            return {
                "tier": tier,
                "group": group,
                "family": family,
                "path": face_path.relative_to(BANK_ROOT).as_posix(),
                "slot": slot,
                "status": "rejected_blocklist",
                "names": names[:2],
            }

        best_cmap = tt.getBestCmap() or {}
        thai_hits = [cp for cp in THAI_87 if cp in best_cmap]
        ascii_hits = [cp for cp in ASCII_94 if cp in best_cmap]

        # Check legacy non-Unicode cmap presence if Thai count is low
        legacy_8bit_hits = 0
        if "cmap" in tt:
            for st in tt["cmap"].tables:
                if not st.isUnicode() and st.cmap:
                    legacy_8bit_hits = max(
                        legacy_8bit_hits,
                        sum(1 for cp in range(0xA1, 0xFC) if cp in st.cmap),
                    )

        # Check PUA slots in all Unicode cmaps + best_cmap
        pua_cps: set[int] = set()
        for cp in PUA_TO_THAI:
            if cp in best_cmap:
                pua_cps.add(cp)

        # GSUB alternates reachable from Thai_87
        gsub_graph = _collect_gsub_1to1_graph(tt)
        gsub_all_alts: set[str] = set()
        gsub_yo_tho_alts: set[str] = set()
        gsub_above_alts: set[str] = set()
        gsub_below_alts: set[str] = set()
        thai_base_gnames: set[str] = set()

        for cp in thai_hits:
            gname = best_cmap[cp]
            thai_base_gnames.add(gname)
            alts = _reachable(gsub_graph, gname)
            gsub_all_alts.update(alts)
            if cp in DESCENDER_BASE:
                gsub_yo_tho_alts.update(alts)
            elif cp in ABOVE_MARKS:
                gsub_above_alts.update(alts)
            elif cp in BELOW_MARKS:
                gsub_below_alts.update(alts)

        # Outline format, composites, winding polarity
        outline_fmt = "glyf" if "glyf" in tt else ("CFF" if "CFF " in tt else "other")
        composite_count = 0
        if outline_fmt == "glyf":
            glyf_tbl = tt["glyf"]
            for gname in thai_base_gnames | gsub_all_alts:
                if gname in glyf_tbl and glyf_tbl[gname].isComposite():
                    composite_count += 1

        gset = tt.getGlyphSet()
        pos_areas = 0
        neg_areas = 0
        for cp in SAMPLE_CONSONANTS:
            if cp in best_cmap:
                gn = best_cmap[cp]
                if gn in gset:
                    pen = AreaPen(gset)
                    try:
                        gset[gn].draw(pen)
                        if pen.value > 0:
                            pos_areas += 1
                        elif pen.value < 0:
                            neg_areas += 1
                    except Exception:  # noqa: BLE001, S110
                        pass
        winding = "CCW_pos" if pos_areas > neg_areas else ("CW_neg" if neg_areas > pos_areas else "mixed_or_empty")

        # Acceptance gate
        if group.startswith("thai") or tier == "tier2":
            if len(thai_hits) >= 80:
                status = "accepted"
            elif legacy_8bit_hits >= 40:
                status = "rejected_legacy_non_unicode_cmap"
            else:
                status = "rejected_low_thai_coverage"
        elif group.startswith("latin"):
            status = "accepted" if len(ascii_hits) >= 90 else "rejected_low_ascii_coverage"
        else:  # ood_symbols
            status = "accepted"

        return {
            "tier": tier,
            "group": group,
            "family": family,
            "path": face_path.relative_to(BANK_ROOT).as_posix(),
            "slot": slot,
            "was_instantiated": was_instantiated,
            "status": status,
            "family_name": names[0] if names else family,
            "thai_cmap": len(thai_hits),
            "ascii_cmap": len(ascii_hits),
            "legacy_8bit_cmap": legacy_8bit_hits,
            "pua_mapped": len(pua_cps),
            "gsub_thai_alts": len(gsub_all_alts),
            "gsub_yo_tho_alts": len(gsub_yo_tho_alts),
            "gsub_above_alts": len(gsub_above_alts),
            "gsub_below_alts": len(gsub_below_alts),
            "outline_fmt": outline_fmt,
            "thai_composites": composite_count,
            "winding": winding,
            "size_kb": round(face_path.stat().st_size / 1024, 1),
        }


def _discover_tier2_families(sub_dir: Path, kind: str) -> dict[str, list[Path]]:
    groups: dict[str, list[Path]] = defaultdict(list)
    for p in sorted(sub_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in FONT_EXTS:
            continue
        stem = p.stem
        if kind == "tlwg":
            fam = stem.split("-", 1)[0]
        elif kind == "sipa":
            if "new" in stem.lower():
                fam = "TH Sarabun New"
            elif re.search(r"\bit\b", stem.lower()):
                fam = "TH Sarabun IT"
            else:
                fam = "TH Sarabun PSK"
        else:  # js
            parts = stem.split("-")
            # e.g. JS-Chanok-Normal -> JS Chanok
            fam = f"{parts[0]} {parts[1]}" if len(parts) >= 2 else stem
        groups[fam].append(p)
    return dict(sorted(groups.items()))


def main() -> None:
    records: list[dict[str, Any]] = []

    # 1. Tier 1
    for group_root, group_label, is_ood in (
        (TIER1_DIR / "thai", "thai", False),
        (TIER1_DIR / "latin", "latin", False),
        (TIER1_DIR / "ood_symbols", "ood_symbols", True),
    ):
        if not group_root.exists():
            continue
        if is_ood:
            fam_dirs = [(p.name, "ood_symbols", p) for p in sorted(group_root.iterdir()) if p.is_dir()]
        else:
            fam_dirs = []
            for cluster_dir in sorted(group_root.iterdir()):
                if cluster_dir.is_dir():
                    for fam_dir in sorted(cluster_dir.iterdir()):
                        if fam_dir.is_dir():
                            fam_dirs.append((fam_dir.name, f"{group_label}/{cluster_dir.name}", fam_dir))

        for fam_name, grp, fam_dir in fam_dirs:
            raw_fonts = sorted(p for p in fam_dir.rglob("*") if p.is_file() and p.suffix.lower() in FONT_EXTS)
            candidates = _inst_if_variable(raw_fonts, Path("tier1") / grp / fam_name)
            selected = _select_up_to_4_faces(candidates, is_ood_symbols=is_ood)
            for p, was_inst, slot in selected:
                records.append(_audit_face(p, was_inst, slot, "tier1", grp, fam_name))

    # 2. Tier 2
    for sub_name, grp_label in (("tlwg", "tlwg"), ("sipa", "sipa"), ("js", "js")):
        sub_dir = TIER2_DIR / sub_name
        if not sub_dir.exists():
            continue
        fam_map = _discover_tier2_families(sub_dir, sub_name)
        for fam_name, paths in fam_map.items():
            candidates = [(p, False) for p in paths]
            selected = _select_up_to_4_faces(candidates, is_ood_symbols=False)
            for p, was_inst, slot in selected:
                records.append(_audit_face(p, was_inst, slot, "tier2", grp_label, fam_name))

    accepted = [r for r in records if r["status"] == "accepted"]
    rejected = [r for r in records if r["status"] != "accepted"]

    # Summarize totals
    def _disk_mb(path: Path) -> float:
        if not path.exists():
            return 0.0
        return round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / (1024 * 1024), 2)

    summary = {
        "total_selected_faces": len(records),
        "accepted_faces": len(accepted),
        "rejected_faces": len(rejected),
        "tier1_accepted_faces": sum(1 for r in accepted if r["tier"] == "tier1"),
        "tier2_accepted_faces": sum(1 for r in accepted if r["tier"] == "tier2"),
        "accepted_families_by_group": {
            grp: len({r["family"] for r in accepted if r["group"] == grp})
            for grp in sorted({r["group"] for r in accepted})
        },
        "total_thai_gsub_alts_accepted": sum(r["gsub_thai_alts"] for r in accepted if r["group"].startswith("thai") or r["tier"] == "tier2"),
        "total_yo_tho_alts_accepted": sum(r["gsub_yo_tho_alts"] for r in accepted if r["group"].startswith("thai") or r["tier"] == "tier2"),
        "total_pua_mapped_accepted": sum(r["pua_mapped"] for r in accepted if r["group"].startswith("thai") or r["tier"] == "tier2"),
        "disk_mb": {
            "tier1": _disk_mb(TIER1_DIR),
            "tier2": _disk_mb(TIER2_DIR),
            "instantiated": _disk_mb(INST_DIR),
            "cache": _disk_mb(BANK_ROOT / "_cache"),
        },
    }

    MANIFEST_PATH.write_text(
        json.dumps({"summary": summary, "accepted": accepted, "rejected": rejected}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    lines = [
        "# Font Bank Audit Report",
        "",
        f"- **Selected faces**: {summary['total_selected_faces']} (`{summary['accepted_faces']}` accepted, `{summary['rejected_faces']}` rejected)",
        f"- **Tier 1 accepted**: `{summary['tier1_accepted_faces']}` faces across `{sum(v for k, v in summary['accepted_families_by_group'].items() if k.startswith(('thai', 'latin', 'ood')))}` families",
        f"- **Tier 2 accepted**: `{summary['tier2_accepted_faces']}` faces across `{sum(v for k, v in summary['accepted_families_by_group'].items() if k in ('tlwg', 'sipa', 'js'))}` families",
        f"- **Thai `GSUB` alternates harvested**: `{summary['total_thai_gsub_alts_accepted']}` total (`{summary['total_yo_tho_alts_accepted']}` descender-less `ญ`/`ฐ`)",
        f"- **Legacy PUA slots mapped (`PUA_TO_THAI`)**: `{summary['total_pua_mapped_accepted']}`",
        f"- **Disk usage (MB)**: `tier1={summary['disk_mb']['tier1']}`, `tier2={summary['disk_mb']['tier2']}`, `instantiated={summary['disk_mb']['instantiated']}`, `_cache={summary['disk_mb']['cache']}`",
        "",
        "## Accepted Families by Group",
        "",
        "| Tier | Group | Families | Faces | Thai cmap (min-max) | GSUB Alts | Yo/Tho Alts | PUA Slots | Composites |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|",
    ]

    by_grp: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in accepted:
        by_grp[(r["tier"], r["group"])].append(r)

    for (tier, grp), rows in sorted(by_grp.items()):
        fams = len({r["family"] for r in rows})
        tc_min = min(r["thai_cmap"] for r in rows)
        tc_max = max(r["thai_cmap"] for r in rows)
        gsub_sum = sum(r["gsub_thai_alts"] for r in rows)
        yt_sum = sum(r["gsub_yo_tho_alts"] for r in rows)
        pua_sum = sum(r["pua_mapped"] for r in rows)
        comp_sum = sum(r["thai_composites"] for r in rows)
        lines.append(
            f"| {tier} | {grp} | {fams} | {len(rows)} | {tc_min}–{tc_max}/87 | {gsub_sum} | {yt_sum} | {pua_sum} | {comp_sum} |"
        )

    if rejected:
        lines.extend([
            "",
            "## Rejected Faces",
            "",
            "| Tier | Group | Family | File | Status | Thai Unicode | Legacy 8-bit |",
            "|---|---|---|---|---|---:|---:|",
        ])
        for r in rejected:
            lines.append(
                f"| {r['tier']} | {r['group']} | {r['family']} | `{Path(r['path']).name}` | `{r['status']}` | {r.get('thai_cmap', 0)}/87 | {r.get('legacy_8bit_cmap', 0)} |"
            )

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
