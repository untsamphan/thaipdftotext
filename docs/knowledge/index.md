---
okf_version: "0.2"
---

# Thai PDF to Text Knowledge Base

Technical know-how for converting poorly encoded Thai PDFs into plain text, distilled from the 91-volume MBU PDF audit in `thaipitaka` and maintained in Open Knowledge Format (OKF) v0.2.

## Categories

- [Encoding & Layout Pitfalls](./pitfalls/index.md) - Legacy Thai PUA glyphs, `ToUnicode` CMap gaps, broken combining sequences, intracluster spaces, and superscript jumps.
- [Conversion Pipeline](./pipeline/index.md) - Staged extraction architecture and checksum-bound span override contracts.
