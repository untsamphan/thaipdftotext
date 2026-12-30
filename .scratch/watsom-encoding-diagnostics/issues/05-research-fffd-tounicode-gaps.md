Status: needs-triage
Type: research

# Research: Audit `U+FFFD` `ToUnicode` gaps in 5 Thai Dhamma PDFs

Blocked by: 04

## Question

Across `Book_Dhama in1hand_web.pdf`, `book_Saitrong_Luangta_web.pdf`, `Book_KaeFaoDoo_Web.pdf`, `KarnRooTham.pdf`, and `mindfulness-the-secret-to-introspection.pdf`, which specific glyphs in `ChulabhornLikitText-*`, `DBGillSiamX-Light`, `DBThaiTextX-*`, `JSJindara-*`, `CordiaNew-Bold`, etc. map to `U+FFFD` in their `ToUnicode` CMaps, and are they deterministically recoverable from embedded font outlines or glyph names?

## Definition of Done

1. A per-book / per-font table listing each `FFFD` source code (CID / byte), font `BaseFont`, occurrence count, and surrounding extracted context.
2. At least one embedded font outline / glyph-name inspection per distinct font family showing whether the glyph shape is consistent (e.g., `nikhahit` `ํ`, `sara aa` `า`, tone marks) or varies across subsets.
3. A clear recommendation (fixable via font-specific rule vs. unrecoverable without OCR/manual dictionary) recorded in `.scratch/watsom-encoding-diagnostics/` or `docs/knowledge/pitfalls/` if a reusable pitfall is confirmed.
4. No changes to `decode.py` or `normalize.py` in this ticket.
