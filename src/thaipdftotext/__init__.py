"""Convert poorly encoded Thai PDFs into plain text with encoding diagnostics."""

from thaipdftotext.decode import PUA_TO_THAI, decode_glyphs
from thaipdftotext.normalize import normalize_thai_text

__all__ = ["PUA_TO_THAI", "decode_glyphs", "normalize_thai_text"]
__version__ = "0.1.0"
