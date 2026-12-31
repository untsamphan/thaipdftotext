#!/usr/bin/env python3
"""Offline Phase A CLI to audit embedded PDF fonts using Stages 0-4 outline verification.

Does not modify ``raw_text`` or ``decoded_text``. Optional ``--oracle`` supports
out-of-band OCR verification hooks (e.g. OpenThai2.2-OCR-Text ONNX) without adding
ML/ONNX dependencies to core ``pyproject.toml``.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from thaipdftotext.outline.audit import OracleHook, audit_pdf
from thaipdftotext.outline.model import DEFAULT_TAU_SIM, load_default_model


def _load_oracle_hook(spec: str) -> OracleHook:
    """Resolve optional out-of-band oracle hook from ``module:factory`` spec."""
    if spec == "openthai-ocr":
        raise RuntimeError(
            "Optional oracle 'openthai-ocr' (OpenThai2.2-OCR-Text ONNX) is not bundled in core. "
            "Install it out-of-band and pass '--oracle your_module:make_oracle'."
        )
    if ":" not in spec:
        raise ValueError(f"Invalid --oracle spec '{spec}': expected 'module:callable' or 'openthai-ocr'")
    mod_name, attr_name = spec.split(":", 1)
    module = importlib.import_module(mod_name)
    factory = getattr(module, attr_name)
    hook = factory()
    if not callable(hook):
        raise TypeError(f"Oracle factory '{spec}' did not return a callable hook")
    return hook  # type: ignore[no-any-return]


def _format_table(reports: list[dict[str, Any]], *, only_alerts: bool = False) -> str:
    header = (
        f"{'PDF':<32} {'FONT':<24} {'TYPE':<9} {'N':>4} "
        f"{'VER':>4} {'MIS':>4} {'PUA':>4} {'NUM':>4} {'TOFU':>4} {'OOD':>4} "
        f"{'CFF_ACC':>7} ALERTS"
    )
    lines = [header, "-" * len(header)]
    for rep in reports:
        pdf_name = Path(rep["pdf"]).name[:32]
        for font in rep["fonts"]:
            if only_alerts and not font["alerts"]:
                continue
            counts = font["counts"]
            cff_acc = (
                f"{font['macthai_cff_consensus_accuracy'] * 100:6.2f}%"
                if font["macthai_cff_consensus_accuracy"] is not None
                else "      -"
            )
            alerts_str = ",".join(font["alerts"]) if font["alerts"] else "-"
            font_name = (font["base_font"] or "(unnamed)")[:24]
            subtype = font["subtype"].lstrip("/")[:9]
            lines.append(
                f"{pdf_name:<32} {font_name:<24} {subtype:<9} {font['glyph_count']:>4} "
                f"{counts['verified']:>4} {counts['mismap_suspected']:>4} "
                f"{counts['pua_unmapped']:>4} {counts['thai_numeral_in_ascii']:>4} "
                f"{counts['tofu_box']:>4} {counts['abstained_ood']:>4} "
                f"{cff_acc:>7} {alerts_str}"
            )
    return "\n".join(lines)


def _format_summary_lines(reports: list[dict[str, Any]]) -> str:
    n_pdfs = len(reports)
    n_fonts = sum(r["font_count"] for r in reports)
    mismap_fonts = sum(r["alerts"]["mismap_suspected_fonts"] for r in reports)
    tofu_fonts = sum(r["alerts"]["tofu_box_fonts"] for r in reports)
    pua_fonts = sum(r["alerts"]["pua_unmapped_fonts"] for r in reports)
    thai_num_fonts = sum(r["alerts"]["thai_numeral_in_ascii_fonts"] for r in reports)
    return (
        f"Summary: pdfs={n_pdfs} fonts={n_fonts} "
        f"mismap_fonts={mismap_fonts} tofu_fonts={tofu_fonts} "
        f"pua_fonts={pua_fonts} thai_numeral_ascii_fonts={thai_num_fonts}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify embedded PDF font outlines against /ToUnicode and /Differences (Stages 0-4)."
    )
    parser.add_argument("pdfs", nargs="+", type=Path, help="PDF file path(s) to audit.")
    parser.add_argument(
        "--json",
        action="store_true",
        dest="emit_json",
        help="Emit structured JSON report to stdout instead of the tabular report.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write structured JSON report to the given file path.",
    )
    parser.add_argument(
        "--tau-sim",
        type=float,
        default=DEFAULT_TAU_SIM,
        help=f"Minimum Stage 2 prototype cosine similarity threshold (default: {DEFAULT_TAU_SIM}).",
    )
    parser.add_argument(
        "--oracle",
        type=str,
        default=None,
        help=(
            "Optional out-of-band OCR oracle hook ('module:callable' or 'openthai-ocr' for "
            "OpenThai2.2-OCR-Text ONNX boundary; no core ML/ONNX dependency)."
        ),
    )
    parser.add_argument(
        "--only-alerts",
        action="store_true",
        help="In tabular output, display only fonts with active alerts.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    oracle_hook: OracleHook | None = None
    if args.oracle:
        try:
            oracle_hook = _load_oracle_hook(args.oracle)
        except (ImportError, AttributeError, TypeError, ValueError, RuntimeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    model = load_default_model()
    reports: list[dict[str, Any]] = []
    for pdf_path in args.pdfs:
        if not pdf_path.is_file():
            print(f"error: PDF not found: {pdf_path}", file=sys.stderr)
            return 2
        reports.append(audit_pdf(pdf_path, model=model, tau_sim=args.tau_sim, oracle=oracle_hook))

    payload: dict[str, Any] = {
        "schema_version": 1,
        "count": len(reports),
        "reports": reports,
    }
    json_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json_text, encoding="utf-8")

    if args.emit_json:
        sys.stdout.write(json_text)
    else:
        print(_format_table(reports, only_alerts=args.only_alerts))
        print(_format_summary_lines(reports))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
