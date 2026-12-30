Status: resolved
Type: task

# Collect fonts recursively inside Form XObjects

## Problem

Pages whose text is drawn inside `/Form` XObjects (such as `Satipattan.pdf`, which has no `/Font` directly on page `/Resources`) report `fonts: 0` and an empty `fonts.json`.

## Requirements

- Walk page `/Resources` → `/Font` and recursively descend into `/Resources` → `/XObject` entries whose `/Subtype` is `/Form`.
- Track visited indirect object references per page to prevent infinite recursion on cyclic `/XObject` graphs.
- Handle missing or indirect `/Resources`, `/Font`, and `/XObject` objects gracefully.
- Reuse the existing content-hash deduplication descriptor and `pdf_pages` tracking.
- Preserve `raw.txt` and `decoded.txt` byte-identically.

## Acceptance Criteria

- Synthetic PDF test confirms a font placed only inside a nested `/Form` XObject is recorded in `fonts.json`, `summary.json` `fonts` count, and `pdf_pages`.
- Synthetic PDF test confirms a cyclic `/Form` XObject reference terminates cleanly without raising.
- Existing committed sample `samples/02_unknown_pua_f71b_mbu68_p925.pdf` produces byte-identical `raw.txt` and `decoded.txt`.
- Local corpus verification: `Satipattan.pdf` reports `fonts: 24`, and page 5 includes `ToUnicode` SHA-256 prefixes `c8642b016e3e` (`/DABKBE+PSL-Display`), `b2a491ce4558` (`/DAGDDI+UPCABold`), and `055f2bd096d8` (`/DAGIDM+PSL-DisplayBold`).

## Comments

- Resolved in commit `c41280f`.
