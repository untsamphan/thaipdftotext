"""ToUnicode CMap parsing and bounded lookup caching."""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import Any

CMAP_MAPS_CACHE_MAXSIZE = 256
_CMAP_MAPS_CACHE: OrderedDict[str, tuple[dict[int, str], dict[int, str]]] = OrderedDict()


def _hex_contains_fffd(hex_value: str) -> bool:
    """Return True if a hex UTF-16BE CMap destination contains U+FFFD."""
    cleaned = hex_value.strip().upper()
    if not cleaned or len(cleaned) % 4 != 0 or not re.fullmatch(r"[0-9A-F]+", cleaned):
        return False
    return any(cleaned[idx : idx + 4] == "FFFD" for idx in range(0, len(cleaned), 4))


def _fffd_codes_in_bfrange(low: str, high: str, destination: str) -> tuple[set[str], list[str]]:
    """Return source codes mapped to U+FFFD and any parse errors for one bfrange entry."""
    codes: set[str] = set()
    errors: list[str] = []
    valid_range = len(low) == len(high) and len(low) % 2 == 0 and int(high, 16) >= int(low, 16)
    if destination.startswith("["):
        items = re.findall(r"<([^>]+)>", destination)
        if len(items) != (int(high, 16) - int(low, 16) + 1):
            errors.append("bfrange_destination_array_length")
        if valid_range:
            low_val = int(low, 16)
            range_len = int(high, 16) - low_val
            width = len(low)
            for offset, item in enumerate(items):
                if offset > range_len:
                    break
                if _hex_contains_fffd(item):
                    codes.add(f"{low_val + offset:0{width}X}")
    elif valid_range:
        dest_hex = destination[1:-1].strip().upper()
        if len(dest_hex) >= 4 and len(dest_hex) % 4 == 0 and re.fullmatch(r"[0-9A-F]+", dest_hex):
            low_val = int(low, 16)
            range_len = int(high, 16) - low_val
            width = len(low)
            prefix_has_fffd = any(
                dest_hex[idx : idx + 4] == "FFFD" for idx in range(0, len(dest_hex) - 4, 4)
            )
            if prefix_has_fffd:
                for offset in range(range_len + 1):
                    codes.add(f"{low_val + offset:0{width}X}")
            else:
                dest_start = int(dest_hex[-4:], 16)
                dest_end = dest_start + range_len
                if dest_start <= 0xFFFD <= dest_end:
                    codes.add(f"{low_val + (0xFFFD - dest_start):0{width}X}")
    return codes, errors


def parse_cmap_source_ranges(cmap: str) -> dict[str, Any]:
    """Inventory explicit bfchar/bfrange source codes in a ToUnicode CMap."""
    text = re.sub(r"%[^\r\n]*", "", cmap)
    ranges: list[dict[str, Any]] = []
    errors: list[str] = []
    fffd_source_codes: set[str] = set()
    for kind in ("bfchar", "bfrange"):
        for block in re.finditer(rf"(\d+)\s+begin{kind}\b(.*?)end{kind}\b", text, re.DOTALL):
            if kind == "bfchar":
                entries = re.findall(r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>", block.group(2))
                source_pairs = [(entry[0], entry[0]) for entry in entries]
                for src, destination in entries:
                    if len(src) % 2 == 0 and _hex_contains_fffd(destination):
                        fffd_source_codes.add(src.upper())
            else:
                entries = re.findall(
                    r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>\s*(<[^>]+>|\[[^\]]*\])",
                    block.group(2),
                    re.DOTALL,
                )
                source_pairs = [(entry[0], entry[1]) for entry in entries]
                for low, high, destination in entries:
                    range_fffd, range_errors = _fffd_codes_in_bfrange(low, high, destination)
                    fffd_source_codes.update(range_fffd)
                    errors.extend(range_errors)
            if len(entries) != int(block.group(1)):
                errors.append(f"{kind}_declared_entry_count")
            for low, high in source_pairs:
                if len(low) != len(high) or len(low) % 2 or int(high, 16) < int(low, 16):
                    errors.append("invalid_source_range")
                    continue
                ranges.append({"start": low.upper(), "end": high.upper(), "bytes": len(low) // 2})
    if "usecmap" in text:
        errors.append("inherited_cmap_not_resolved")
    if not ranges:
        errors.append("no_explicit_source_mapping")
    return {
        "source_code_ranges": ranges,
        "source_code_widths": sorted({entry["bytes"] for entry in ranges}),
        "parse_errors": sorted(set(errors)),
        "fffd_source_codes": sorted(fffd_source_codes),
    }


def _parse_tounicode_maps(cmap: str | None, sha256: str | None) -> tuple[dict[int, str], dict[int, str]]:
    """Parse 1-byte and 2-byte bfchar/bfrange entries from a ToUnicode CMap."""
    if not cmap:
        return {}, {}
    if sha256 is not None and sha256 in _CMAP_MAPS_CACHE:
        _CMAP_MAPS_CACHE.move_to_end(sha256)
        return _CMAP_MAPS_CACHE[sha256]
    single_byte: dict[int, str] = {}
    two_byte: dict[int, str] = {}
    cleaned = re.sub(r"%[^\r\n]*", "", cmap)
    for block in re.findall(r"\d+\s+beginbfchar\b(.*?)endbfchar\b", cleaned, re.DOTALL):
        for src, dst in re.findall(r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>", block):
            if len(dst) % 4 != 0:
                continue
            decoded = "".join(chr(int(dst[i : i + 4], 16)) for i in range(0, len(dst), 4))
            if len(src) == 2:
                single_byte[int(src, 16)] = decoded
            elif len(src) == 4:
                two_byte[int(src, 16)] = decoded
    for block in re.findall(r"\d+\s+beginbfrange\b(.*?)endbfrange\b", cleaned, re.DOTALL):
        for low, high, dst in re.findall(
            r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>\s*(<[^>]+>|\[[^\]]*\])", block, re.DOTALL
        ):
            if len(low) != len(high) or len(low) not in (2, 4):
                continue
            target = single_byte if len(low) == 2 else two_byte
            low_val, high_val = int(low, 16), int(high, 16)
            if dst.startswith("["):
                for offset, item in enumerate(re.findall(r"<([^>]+)>", dst)):
                    if offset <= high_val - low_val and len(item) % 4 == 0:
                        target[low_val + offset] = "".join(
                            chr(int(item[i : i + 4], 16)) for i in range(0, len(item), 4)
                        )
            else:
                dest_hex = dst[1:-1].strip()
                if len(dest_hex) >= 4 and len(dest_hex) % 4 == 0:
                    prefix = "".join(
                        chr(int(dest_hex[i : i + 4], 16)) for i in range(0, len(dest_hex) - 4, 4)
                    )
                    dest_start = int(dest_hex[-4:], 16)
                    for offset in range(high_val - low_val + 1):
                        target[low_val + offset] = prefix + chr(dest_start + offset)
    result = (single_byte, two_byte)
    if sha256 is not None:
        _CMAP_MAPS_CACHE[sha256] = result
        _CMAP_MAPS_CACHE.move_to_end(sha256)
        while len(_CMAP_MAPS_CACHE) > CMAP_MAPS_CACHE_MAXSIZE:
            _CMAP_MAPS_CACHE.popitem(last=False)
    return result


def _parse_single_byte_tounicode(cmap: str | None, sha256: str | None) -> dict[int, str]:
    """Parse single-byte bfchar/bfrange entries from a ToUnicode CMap."""
    return _parse_tounicode_maps(cmap, sha256)[0]
