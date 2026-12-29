# Sample Badly Encoded Thai PDFs

Single-page PDFs extracted verbatim from the MBU 91-volume reference archive (`thaipitaka/data_sources/pdf-mbu/`), preserving the original embedded fonts, `ToUnicode` CMaps, and content streams.

| File | Source | Defect types | Expected warnings |
| --- | --- | --- | --- |
| `01_pua_yo_ying_mbu68_p182.pdf` | MBU 68, PDF p. 182 (label 178) | Windows PUA `U+F70F` (`ญ`, 2 hits) in `อภิ<U+F70F>ฺเ<U+F70F>ยฺย` | *(none after decoding)* |
| `02_unknown_pua_f71b_mbu68_p925.pdf` | MBU 68, PDF p. 925 (label 921) | Unrecoverable `U+F71B` zero-advance rectangle (`ภิกฺขเ<U+F71B>ว`), `U+F70F` (3 hits), `U+F700` (6 hits), and 2 upward `tm[5]` jumps (superscripts) | `unknown_private_use_characters`, `content_stream_upward_jump` |
| `03_unknown_pua_f71b_lexical_mbu09_p536.pdf` | MBU 9, PDF p. 536 (label 536) | `U+F71B` inside a word needing tone relocation (`นายบา<U+F71B>น` → `นายบ้าน`) | `unknown_private_use_characters` |
| `04_intracluster_space_mbu03_p89.pdf` | MBU 3, PDF p. 89 (label 89) | Literal `Tj 0x20` + extractor-inferred space inside Sara Am (`ํ  ้า`) | `intracluster_space_detected` |
| `05_intracluster_space_mbu02_p364.pdf` | MBU 2, PDF p. 364 (label 364) | Single literal `Tj 0x20` space inside Sara Am (`ํ ้า`) | `intracluster_space_detected` |

## Quick Test

```bash
.venv/bin/thaipdftotext samples/02_unknown_pua_f71b_mbu68_p925.pdf --diagnostics-dir .tmp/sample02
cat .tmp/sample02/summary.json
```
