# Encoding & Layout Pitfalls

Recurring defects observed in poorly encoded Thai PDFs and rules for handling them safely.

## Concepts

- [Legacy Thai PUA Glyphs](./thai-pua-glyphs.md) - Windows/Mac positional glyph tables, the `U+F70F` Yo Ying trap, and why unverified PUA codes like `U+F71B` must never be mapped blindly.
- [Fonts & ToUnicode CMaps](./cmap-and-fonts.md) - Auditing explicit `bfchar`/`bfrange` mappings separately from extracted text and inspecting embedded font outlines.
- [Glyph-Name Leaks & Symbol-Mapped ToUnicode](./glyph-leaks-and-symbol-cmaps.md) - Detecting leaked `/afii` and `/f7xx;` glyph-name tokens and symbol-mapped `ToUnicode` output.
- [Combining Order, Spacing & Superscripts](./combining-order-and-spacing.md) - Why standard Unicode NFC/NFD fails on Thai, literal spaces inside combining clusters, and upward `tm[5]` jumps.
- [Unfixable PDF Artifacts (Notice, No Auto-Fix)](./unfixable-pdf-artifacts.md) - Living catalog of verified upstream PDF defects and benign anomalies intentionally preserved with warnings.
