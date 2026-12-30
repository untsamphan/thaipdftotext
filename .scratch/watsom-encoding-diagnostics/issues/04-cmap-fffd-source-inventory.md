Status: resolved
Type: task

# Inventory `U+FFFD` destination source codes in `ToUnicode` CMap parser

## Problem

Five corpus books contain 15,608 `U+FFFD` replacement characters whose `ToUnicode` CMaps explicitly map source codes to `<FFFD>`. Page-level `replacement_character` warnings do not identify which fonts or source codes are responsible.

## Requirements

- Extend `parse_cmap_source_ranges` to collect explicit `bfchar` and `bfrange` source codes whose destination maps to `U+FFFD` (e.g., `fffd_source_codes`: sorted list of uppercase hex source codes).
- Keep all existing keys in `parse_cmap_source_ranges` return dict unchanged.
- Do not modify `raw.txt` or `decoded.txt`.

## Acceptance Criteria

- Automated test verifies `bfchar` and `bfrange` (both range and array forms) mapping to `<FFFD>` / `<fffd>` are reported accurately, while CMaps without `FFFD` return an empty list.
- Existing `parse_cmap_source_ranges` test continues to pass unchanged.

## Comments

- Resolved in commit `23ca604` (multi-code-unit UTF-16BE `U+FFFD` detection added in `9cfeffe`).
