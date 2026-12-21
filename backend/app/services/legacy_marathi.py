"""Local Shivaji01 glyph decoding for migration, never send names to a third party.

Glyph correspondences cross-checked against the historical Shivaji converter
(https://github.com/sanskrit-coders/tech_hindi_font_converters).
Unrecognised glyphs require human review; this is not transliteration.
"""
import re
import unicodedata

# Full and half glyphs are distinct in this legacy visual encoding.
_FULL = dict(zip("KkCzTZDtdfprh", "खकछठटढडतदफपरह"))
_HALF = dict(zip("GgcJjHNqQnPBbmylvSYs", "घगचझजञणथधनपभबमयलवशषस"))
_GLYPHS = {**_FULL, **{k: v+"्" for k,v in _HALF.items()},
    "#":"ख्", "@":"क्", "%":"त्", "L":"ळ", "=":"ङ", "x":"क्ष्",
    "~":"त्र", "&":"ज्ञ", "V":"द्य", "Ù":"न्न", "E":"श्र्", "*":"ह्म",
    "w":"द्ध", "É":"रु", "$":"रू", "Ë":"क्र", "W":"द्व", "<":"त्त्",
    ">":"क्त", "_":"द्द", "`":"्र", "/":"्र", "AaO":"औ", "AÝ":"औ",
    "Aao":"ओ", "Aa":"आ", "A":"अ", "eo":"ऐ", "e":"ए", "š":"ई",
    "[":"इ", "]":"उ", "?":"ऋ", "aO":"ौ", "Ý":"ौ", "O":"ै", "I":"ी",
    "U":"ू", "u":"ु", "R":"ृ", "ao":"ो", "o":"े", "a":"ा",
    "^M":"ँ", "M":"ं", "^":"ॅ", "Á":":", "|":"ऽ", "\\":"्",
    "(": "ह्य", ")":"हृ", "+":"ट्ट", "!":"ॐ", "i":"i", "-":"-"}
_TOKEN = re.compile("|".join(re.escape(k) for k in sorted(_GLYPHS,key=len,reverse=True)))
_CONSONANT = "[क-हळक़-य़]"
_MARKS = "[ािीुूृॄेैोौंःँॅॉ]*"

def decode_shivaji(text: str) -> tuple[str, bool]:
    """Return Unicode text and whether every glyph was understood."""
    if not text or re.search(r"[\u0900-\u097f]", text):
        return text, True
    # Decode tokens only once (never feed converted text back into the mapper).
    decoded = _TOKEN.sub(lambda m:_GLYPHS[m.group()],text)
    # A trailing a after a half-glyph supplies the inherent vowel, not long ā.
    decoded = decoded.replace("्ा","").replace("्ो","ो").replace("्ौ","ौ").replace("्े","े").replace("्ै","ै")
    # Visual short-i precedes its entire consonant cluster.
    decoded = re.sub(r'i('+_CONSONANT+r'(?:्'+_CONSONANT+r')*)',r'\1ि',decoded)
    # Visual reph follows its consonant cluster and vowel signs.
    decoded = re.sub(r'('+_CONSONANT+r'(?:्'+_CONSONANT+r')*'+_MARKS+r')-',r'र्\1',decoded)
    decoded = unicodedata.normalize("NFC", decoded).strip()
    return decoded, not bool(re.search(r"[A-Za-z{}<>^~`@#$%&\\]",decoded))
