"""Apply checksum-bound, span-level overrides to font-decoded PDF page text.

Use this stage between PUA decoding and Thai normalization when an embedded font
contains an unrecoverable glyph (for example, a zero-advance rectangle mapped to U+F71B).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PatchEdit:
    """One atomic edit with original and patched half-open character spans."""

    patch_id: str
    original_span: tuple[int, int]
    patched_span: tuple[int, int]
    before: str
    after: str


@dataclass(frozen=True)
class PatchResult:
    """Patched page text plus the ordered ledger of applied edits."""

    text: str
    edits: tuple[PatchEdit, ...]


def load_patches(path: Path) -> dict[str, Any]:
    """Load a patch registry JSON file and validate its schema and span contracts."""
    registry: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if registry.get("schema_version") != 1:
        raise ValueError("Unsupported patch registry schema_version (expected 1)")
    seen_ids: set[str] = set()
    for op in registry.get("operations", []):
        op_id = op["id"]
        if op_id in seen_ids:
            raise ValueError(f"Duplicate patch operation id: {op_id}")
        seen_ids.add(op_id)
        span = op["span"]
        if type(span["start"]) is not int or type(span["end"]) is not int or not 0 <= span["start"] < span["end"]:
            raise ValueError(f"Invalid span in patch operation: {op_id}")
        if (
            not isinstance(span["before"], str)
            or not isinstance(span["after"], str)
            or len(span["before"]) != span["end"] - span["start"]
        ):
            raise ValueError(f"Span bounds and literal disagree in patch operation: {op_id}")
    return registry


def apply_patches(
    decoded_text: str,
    *,
    pdf_sha256: str,
    pdf_page: int,
    registry: dict[str, Any],
) -> PatchResult:
    """Apply matching checksum-bound operations to a single decoded page."""
    selected = [
        op
        for op in registry.get("operations", [])
        if op["source"]["pdf_sha256"] == pdf_sha256 and op["source"]["pdf_page"] == pdf_page
    ]
    if not selected:
        return PatchResult(text=decoded_text, edits=())

    selected.sort(key=lambda op: op["span"]["start"])
    text_hash = hashlib.sha256(decoded_text.encode("utf-8")).hexdigest()
    previous_end = 0
    for op in selected:
        source, span = op["source"], op["span"]
        if source.get("decoded_sha256") != text_hash:
            raise ValueError(f"Decoded page fingerprint mismatch: {op['id']}")
        if span["start"] < previous_end:
            raise ValueError(f"Overlapping patch operations at: {op['id']}")
        if decoded_text[span["start"] : span["end"]] != span["before"]:
            raise ValueError(f"Literal mismatch for patch operation: {op['id']}")
        previous_end = span["end"]

    parts: list[str] = []
    edits: list[PatchEdit] = []
    cursor = 0
    patched_len = 0
    for op in selected:
        span = op["span"]
        unchanged = decoded_text[cursor : span["start"]]
        parts.extend((unchanged, span["after"]))
        patched_len += len(unchanged)
        edits.append(
            PatchEdit(
                patch_id=op["id"],
                original_span=(span["start"], span["end"]),
                patched_span=(patched_len, patched_len + len(span["after"])),
                before=span["before"],
                after=span["after"],
            )
        )
        patched_len += len(span["after"])
        cursor = span["end"]
    parts.append(decoded_text[cursor:])
    return PatchResult(text="".join(parts), edits=tuple(edits))
