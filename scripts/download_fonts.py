#!/usr/bin/env python3
"""Download the finalized Tier 1 + Tier 2 open-licensed font bank into .tmp/font_bank/.

Uses git sparse/shallow clones and stdlib urllib/tarfile so no third-party
download libraries are required. Safe to re-run (idempotent).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tarfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BANK_ROOT = Path(__file__).resolve().parent
CACHE_DIR = BANK_ROOT / "_cache"
TIER1_DIR = BANK_ROOT / "tier1"
TIER2_DIR = BANK_ROOT / "tier2"
STATUS_PATH = BANK_ROOT / "download_status.json"

# Tier 1: 48 families from github.com/google/fonts (SIL OFL 1.1 / Apache-2.0)
TIER1_FAMILIES: dict[str, dict[str, list[str]]] = {
    "thai": {
        "looped": [
            "sarabun",
            "notoserifthai",
            "notosansthailooped",
            "ibmplexsansthailooped",
            "taviraj",
            "trirong",
            "pridi",
            "maitree",
            "athiti",
            "niramit",
            "fahkwang",
        ],
        "loopless": [
            "notosansthai",
            "ibmplexsansthai",
            "anuphan",
            "prompt",
            "kanit",
            "mitr",
            "baijamjuree",
            "chakrapetch",
            "k2d",
            "kodchasan",
            "krub",
        ],
        "calligraphic_display": [
            "charm",
            "charmonman",
            "srisakdi",
            "chonburi",
            "sriracha",
            "pattaya",
            "itim",
            "mali",
        ],
    },
    "latin": {
        "metric_compat": [
            "tinos",
            "arimo",
            "cousine",
            "carlito",
            "caladea",
        ],
        "modern_script": [
            "inter",
            "roboto",
            "opensans",
            "sourceserif4",
            "merriweather",
            "oswald",
            "caveat",
        ],
        "monospace": [
            "jetbrainsmono",
            "firacode",
            "inconsolata",
        ],
    },
    "ood_symbols": {
        "symbols": [
            "notosanssymbols",
            "notosanssymbols2",
            "notosansmath",
        ],
    },
}

# Tier 2C target JS families (normalized without spaces/hyphens/underscores)
JS_TARGETS: dict[str, list[str]] = {
    "JS Chanok": ["chanok"],
    "JS Saksit": ["saksit"],
    "JS Angsumalin": ["angsumalin"],
    "JS Wansika": ["wansika"],
    "JS Chawlewhieng": ["chawlewhieng", "chawlewhiang", "chalewhieng"],
    "JS Chaimongkol": ["chaimongkol"],
    "JS Prasoplarp": ["prasoplarp", "prasoplap"],
    "JS Sadayu": ["sadayu", "sadahu"],
    "JS Thanaporn": ["thanaporn"],
    "JS Wanida": ["wanida"],
}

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

FONT_EXTS = {".ttf", ".otf"}
META_NAMES = {"OFL.txt", "LICENSE.txt", "LICENSE", "COPYING", "README.md", "README.txt"}


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, check=False)


def _is_blocklisted(name: str) -> bool:
    norm = re.sub(r"[^a-z0-9]", "", name.lower())
    return any(b in norm for b in BLOCKLIST_SUBSTRINGS)


def _copy_family_files(src_dir: Path, dst_dir: Path) -> list[str]:
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for p in sorted(src_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() in FONT_EXTS or p.name in META_NAMES:
            if _is_blocklisted(p.name):
                continue
            rel = p.relative_to(src_dir)
            out = dst_dir / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, out)
            if p.suffix.lower() in FONT_EXTS:
                copied.append(rel.as_posix())
    return copied


def download_tier1() -> dict[str, Any]:
    repo = CACHE_DIR / "google_fonts"
    result: dict[str, Any] = {"ok": False, "found": {}, "missing": [], "errors": []}

    if not (repo / ".git").exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        cp = _run(
            [
                "git",
                "clone",
                "--depth=1",
                "--filter=blob:none",
                "--no-checkout",
                "https://github.com/google/fonts.git",
                str(repo),
            ]
        )
        if cp.returncode != 0:
            result["errors"].append(f"clone failed: {cp.stderr.strip()}")
            return result

    # Discover exact ofl/<name> or apache/<name> paths from tree without fetching blobs
    tree_map: dict[str, str] = {}
    for prefix in ("ofl", "apache"):
        cp = _run(["git", "ls-tree", "--name-only", "HEAD", f"{prefix}/"], cwd=repo)
        if cp.returncode == 0:
            for line in cp.stdout.splitlines():
                line = line.strip().rstrip("/")
                if "/" in line:
                    fam = line.split("/", 1)[1].lower()
                    tree_map.setdefault(fam, line)

    wanted_paths: list[str] = []
    family_targets: list[tuple[str, str, str, str | None]] = []
    for group, clusters in TIER1_FAMILIES.items():
        for cluster, fams in clusters.items():
            for fam in fams:
                rel_repo = tree_map.get(fam.lower())
                if rel_repo:
                    wanted_paths.append(rel_repo)
                    family_targets.append((group, cluster, fam, rel_repo))
                else:
                    result["missing"].append(f"{group}/{cluster}/{fam}")
                    family_targets.append((group, cluster, fam, None))

    if wanted_paths:
        cp_init = _run(["git", "sparse-checkout", "init", "--cone"], cwd=repo)
        if cp_init.returncode != 0:
            result["errors"].append(f"sparse-checkout init failed: {cp_init.stderr.strip()}")
            return result
        cp_set = _run(["git", "sparse-checkout", "set", *sorted(set(wanted_paths))], cwd=repo)
        if cp_set.returncode != 0:
            result["errors"].append(f"sparse-checkout set failed: {cp_set.stderr.strip()}")
            return result
        cp_co = _run(["git", "checkout", "HEAD"], cwd=repo)
        if cp_co.returncode != 0:
            result["errors"].append(f"checkout failed: {cp_co.stderr.strip()}")
            return result

    for group, cluster, fam, rel_repo in family_targets:
        if not rel_repo:
            continue
        src_dir = repo / rel_repo
        if not src_dir.is_dir():
            result["missing"].append(f"{group}/{cluster}/{fam}")
            continue
        if group == "ood_symbols":
            dst_dir = TIER1_DIR / "ood_symbols" / fam
        else:
            dst_dir = TIER1_DIR / group / cluster / fam
        copied = _copy_family_files(src_dir, dst_dir)
        result["found"][fam] = {"repo_path": rel_repo, "font_files": copied}

    result["ok"] = len(result["errors"]) == 0
    return result


def _fetch_url_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "thaipdftotext-fontbank/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def download_tlwg() -> dict[str, Any]:
    out_dir = TIER2_DIR / "tlwg"
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"ok": False, "source": None, "files": [], "errors": []}

    existing = sorted(p.name for p in out_dir.iterdir() if p.suffix.lower() in FONT_EXTS)
    if existing:
        result["ok"] = True
        result["source"] = "cached"
        result["files"] = existing
        return result

    base_url = "https://linux.thai.net/pub/thailinux/software/fonts-tlwg/fonts/"
    tar_url: str | None = None
    cached_tars = sorted(CACHE_DIR.glob("ttf-tlwg-*.tar.*"))
    if cached_tars:
        tar_path = cached_tars[-1]
        tar_url = f"cached:{tar_path.name}"
    else:
        tar_path = Path()

    if not tar_url:
        try:
            html = _fetch_url_bytes(base_url, timeout=20).decode("utf-8", errors="replace")
            matches = re.findall(r'href="(ttf-tlwg-[0-9.]+\.tar\.(?:xz|gz|bz2))"', html)
            if matches:
                def ver_key(name: str) -> tuple[int, ...]:
                    nums = re.findall(r"\d+", name)
                    return tuple(int(n) for n in nums)

                best = max(set(matches), key=ver_key)
                tar_url = base_url + best
        except Exception as exc:  # noqa: BLE001
            result["errors"].append(f"linux.thai.net index failed: {exc}")

    # Fallback: GitHub releases API for tlwg/fonts-tlwg
    if not tar_url:
        try:
            rel_json = json.loads(
                _fetch_url_bytes("https://api.github.com/repos/tlwg/fonts-tlwg/releases/latest", timeout=20)
            )
            for asset in rel_json.get("assets", []):
                name = asset.get("name", "")
                if name.startswith("ttf-tlwg-") and name.endswith((".tar.xz", ".tar.gz")):
                    tar_url = asset["browser_download_url"]
                    break
        except Exception as exc:  # noqa: BLE001
            result["errors"].append(f"github releases fallback failed: {exc}")

    if not tar_url:
        return result

    if not tar_url.startswith("cached:"):
        tar_path = CACHE_DIR / Path(tar_url).name
        tar_path.parent.mkdir(parents=True, exist_ok=True)
        if not tar_path.exists():
            try:
                tar_path.write_bytes(_fetch_url_bytes(tar_url, timeout=60))
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"download {tar_url} failed: {exc}")
                return result

    try:
        with tarfile.open(tar_path, "r:*") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                bname = Path(member.name).name
                if Path(bname).suffix.lower() in FONT_EXTS or bname in META_NAMES:
                    if _is_blocklisted(bname):
                        continue
                    fobj = tf.extractfile(member)
                    if fobj is not None:
                        (out_dir / bname).write_bytes(fobj.read())
    except Exception as exc:  # noqa: BLE001
        result["errors"].append(f"extract {tar_path.name} failed: {exc}")
        return result

    result["files"] = sorted(p.name for p in out_dir.iterdir() if p.suffix.lower() in FONT_EXTS)
    result["source"] = tar_url
    result["ok"] = bool(result["files"])
    return result


def download_sipa() -> dict[str, Any]:
    repo = CACHE_DIR / "SIPAFonts"
    out_dir = TIER2_DIR / "sipa"
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"ok": False, "files": [], "errors": []}

    if not (repo / ".git").exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        cp = _run(["git", "clone", "--depth=1", "https://github.com/epsilonxe/SIPAFonts.git", str(repo)])
        if cp.returncode != 0:
            result["errors"].append(f"SIPAFonts clone failed: {cp.stderr.strip()}")
            return result

    for p in sorted(repo.rglob("*")):
        if not p.is_file():
            continue
        if p.name in META_NAMES or (
            p.suffix.lower() in FONT_EXTS
            and "sarabun" in p.name.lower()
            and "sarabun it" not in p.name.lower()
            and not _is_blocklisted(p.name)
        ):
            shutil.copy2(p, out_dir / p.name)

    result["files"] = sorted(p.name for p in out_dir.iterdir() if p.suffix.lower() in FONT_EXTS)
    result["ok"] = bool(result["files"])
    return result


def download_js_fonts() -> dict[str, Any]:
    repo = CACHE_DIR / "thai-font-collection"
    out_dir = TIER2_DIR / "js"
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "ok": False,
        "matched": {},
        "missing_targets": [],
        "all_js_candidates_in_repo": [],
        "errors": [],
    }

    if not (repo / ".git").exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        for url in (
            "https://github.com/jeffmcneill/thai-font-collection.git",
            "https://codeberg.org/jeffmcneill/thai-font-collection.git",
        ):
            cp = _run(["git", "clone", "--depth=1", "--filter=blob:none", "--no-checkout", url, str(repo)])
            if cp.returncode == 0:
                break
            result["errors"].append(f"clone {url} failed: {cp.stderr.strip()}")
            if repo.exists():
                shutil.rmtree(repo)

    if not (repo / ".git").exists():
        return result

    cp_ls = _run(["git", "ls-tree", "-r", "--name-only", "HEAD"], cwd=repo)
    if cp_ls.returncode != 0:
        result["errors"].append(f"ls-tree failed: {cp_ls.stderr.strip()}")
        return result

    all_paths = [line.strip() for line in cp_ls.stdout.splitlines() if line.strip()]
    js_all = [
        p
        for p in all_paths
        if Path(p).suffix.lower() in FONT_EXTS and re.sub(r"[^a-z0-9]", "", Path(p).stem.lower()).startswith("js")
    ]
    result["all_js_candidates_in_repo"] = js_all

    checkout_paths: list[str] = [p for p in all_paths if Path(p).name in META_NAMES]
    matched_by_target: dict[str, list[str]] = {k: [] for k in JS_TARGETS}

    for rel in all_paths:
        ext = Path(rel).suffix.lower()
        if ext not in FONT_EXTS:
            continue
        bname = Path(rel).name
        if _is_blocklisted(bname):
            continue
        norm = re.sub(r"[^a-z0-9]", "", Path(rel).stem.lower())
        for target_name, needles in JS_TARGETS.items():
            if any(needle in norm for needle in needles):
                checkout_paths.append(rel)
                matched_by_target[target_name].append(rel)

    if checkout_paths:
        _run(["git", "sparse-checkout", "init", "--no-cone"], cwd=repo)
        _run(["git", "sparse-checkout", "set", *sorted(set(checkout_paths))], cwd=repo)
        cp_co = _run(["git", "checkout", "HEAD"], cwd=repo)
        if cp_co.returncode != 0:
            result["errors"].append(f"checkout failed: {cp_co.stderr.strip()}")
            return result

        for rel in sorted(set(checkout_paths)):
            src = repo / rel
            if not src.is_file():
                continue
            if _is_blocklisted(src.name):
                continue
            if src.name in META_NAMES or src.suffix.lower() in FONT_EXTS:
                shutil.copy2(src, out_dir / src.name)

    for tname, paths in matched_by_target.items():
        if paths:
            result["matched"][tname] = [Path(p).name for p in paths]
        else:
            result["missing_targets"].append(tname)

    result["ok"] = any(matched_by_target.values())
    return result


def main() -> None:
    BANK_ROOT.mkdir(parents=True, exist_ok=True)
    status = {
        "tier1": download_tier1(),
        "tier2_tlwg": download_tlwg(),
        "tier2_sipa": download_sipa(),
        "tier2_js": download_js_fonts(),
    }
    STATUS_PATH.write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")

    print("Tier 1:", "OK" if status["tier1"]["ok"] else "ERR",
          f"found={len(status['tier1']['found'])}/48 missing={status['tier1']['missing']}")
    print("Tier 2A (TLWG):", "OK" if status["tier2_tlwg"]["ok"] else "ERR",
          f"files={len(status['tier2_tlwg']['files'])}")
    print("Tier 2B (SIPA):", "OK" if status["tier2_sipa"]["ok"] else "ERR",
          f"files={len(status['tier2_sipa']['files'])}")
    print("Tier 2C (JS):", "OK" if status["tier2_js"]["ok"] else "ERR",
          f"matched={len(status['tier2_js']['matched'])}/10 missing={status['tier2_js']['missing_targets']}")
    if status["tier2_js"]["errors"] or status["tier2_tlwg"]["errors"] or status["tier1"]["errors"]:
        print("Errors:", {k: v["errors"] for k, v in status.items() if v["errors"]})


if __name__ == "__main__":
    main()
