"""Lightweight, zero-scraping movie language detection and normalization."""

from __future__ import annotations

import re

SUPPORTED_LANGUAGES: tuple[str, ...] = (
    "English",
    "Japanese",
    "Korean",
    "Hindi",
    "French",
    "Spanish",
    "German",
    "Italian",
    "Chinese",
    "Turkish",
    "Portuguese",
    "Russian",
    "Other",
)

TMDB_CODE_TO_LANGUAGE: dict[str, str] = {
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "hi": "Hindi",
    "ta": "Hindi",
    "te": "Hindi",
    "kn": "Hindi",
    "ml": "Hindi",
    "bn": "Hindi",
    "mr": "Hindi",
    "pa": "Hindi",
    "fr": "French",
    "es": "Spanish",
    "de": "German",
    "it": "Italian",
    "zh": "Chinese",
    "cn": "Chinese",
    "tr": "Turkish",
    "pt": "Portuguese",
    "ru": "Russian",
}

_OVERVIEW_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(hindi|tamil|telugu|kannada|malayalam|bengali|marathi|punjabi|bollywood|indian)\b", re.I), "Hindi"),
    (re.compile(r"\b(japanese|anime|studio ghibli)\b", re.I), "Japanese"),
    (re.compile(r"\b(south korean|korean)\b", re.I), "Korean"),
    (re.compile(r"\b(french|france)\b.*\b(film|movie|comedy|drama)\b", re.I), "French"),
    (re.compile(r"\b(spanish|mexican|argentine|colombian)\b.*\b(film|movie|drama|thriller)\b", re.I), "Spanish"),
    (re.compile(r"\b(german|austrian)\b.*\b(film|movie|drama)\b", re.I), "German"),
    (re.compile(r"\b(italian)\b.*\b(film|movie|drama|comedy)\b", re.I), "Italian"),
    (re.compile(r"\b(chinese|mandarin|cantonese|hong kong|taiwanese)\b", re.I), "Chinese"),
    (re.compile(r"\b(turkish|turkey)\b", re.I), "Turkish"),
    (re.compile(r"\b(brazilian|portuguese)\b", re.I), "Portuguese"),
    (re.compile(r"\b(russian|soviet)\b", re.I), "Russian"),
)

_INDIAN_TITLE_TOKENS: frozenset[str] = frozenset(
    {
        "pheri", "wasseypur", "satluj", "charlie", "drishyam", "dangal", "lagaan",
        "sholay", "baahubali", "kantara", "pushpa", "salaar", "jawan", "pathaan",
        "taare", "zameen", "munna", "bhai", "swades", "tumbbad", "andhadhun",
        "stree", "kalki", "ratsasan", "soorarai", "kaithi", "mahanati", "premam",
        "udaan", "masaan", "barfi", "devdas", "haider", "omkara", "maqbool",
        "bajrangi", "kahaani", "maharaja", "laapataa", "chhichhore", "padmaavat",
        "tanhaji", "raanjhanaa", "tamasha", "dilwale", "veera", "jodhaa", "chupke",
        "pather", "charulata", "pyaasa", "mughal", "jaane", "andaz", "satya",
        "kumbalangi", "jallikattu", "zindagi", "kabhi", "pyaar", "kuch", "hindustan",
        "sardar", "bhaag", "gully", "vikram", "kgf", "rrr", "dunki", "animal",
        "shershaah", "raazi", "padman", "sanju", "pk", "sita", "ramam", "garuda",
    }
)

_TURKISH_CHARS = set("şŞğĞıİ")
_FRENCH_WORDS = re.compile(r"\b(le|la|les|des|une|aux|dans|avec|pour|sur|est|et|du|au|c'est|d'un|l')\b", re.I)
_SPANISH_WORDS = re.compile(r"\b(el|los|las|del|una|por|para|con|sin|sobre|como|pero|entre|todo|vida|amor|noche)\b", re.I)
_GERMAN_WORDS = re.compile(r"\b(der|die|das|ein|eine|und|mit|von|für|aus|dem|den|nicht|leben|welt)\b", re.I)
_ITALIAN_WORDS = re.compile(r"\b(il|lo|gli|della|delle|degli|alla|nel|nella|per|che|sono|vita|amore|notte|c'era)\b", re.I)
_PORTUGUESE_WORDS = re.compile(r"\b(os|as|dos|das|uma|não|nao|cidade|vida|para|com|pelo|tropa)\b", re.I)
_JAPANESE_ROMAN = re.compile(
    r"\b(no|wa|ga|wo|ni|kara|made|kimi|sen|chihiro|monogatari|kaze|kami|kuro|yume|shin|tachi|mononoke|totoro|akira|ikiru|harakiri|rashomon|yojimbo|seppuku)\b",
    re.I,
)
_KOREAN_ROMAN = re.compile(
    r"\b(gisaengchung|salinui|chueok|busanhaeng|oldeuboi|agassi|taegeukgi|bom|yeoreum|gaeul|gyeoul|sarang|yeoja|namja)\b",
    re.I,
)


def _detect_script(text: str) -> str | None:
    for ch in text:
        code = ord(ch)
        if 0x3040 <= code <= 0x30FF:
            return "Japanese"
        if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF:
            return "Korean"
        if 0x0900 <= code <= 0x0D7F:
            return "Hindi"
        if 0x0400 <= code <= 0x04FF:
            return "Russian"
        if 0x4E00 <= code <= 0x9FFF:
            return "Chinese"
    return None


def infer_language(title: str, original_title: str = "", overview: str = "") -> str:
    """Infer a film's primary language cleanly from metadata, original title, and scripts."""
    if overview:
        snippet = overview[:240]
        for pattern, lang in _OVERVIEW_PATTERNS:
            if pattern.search(snippet):
                return lang

    orig = (original_title or "").strip()
    prim = (title or "").strip()
    probe = orig or prim

    # 1. Non-Latin Unicode scripts are unambiguous
    script_lang = _detect_script(probe) or _detect_script(prim)
    if script_lang:
        return script_lang

    # 2. Turkish-specific letters
    if any(ch in _TURKISH_CHARS for ch in probe):
        return "Turkish"

    # 3. Check well-known Indian romanized title tokens even when originalTitle == primaryTitle
    words = {w.lower() for w in re.findall(r"[A-Za-z]+", probe)}
    if words & _INDIAN_TITLE_TOKENS:
        return "Hindi"

    # 4. If originalTitle differs meaningfully from English primaryTitle, classify foreign Latin title
    norm_prim = re.sub(r"[^a-z0-9]+", "", prim.lower())
    norm_orig = re.sub(r"[^a-z0-9]+", "", orig.lower())
    if orig and norm_orig and norm_orig != norm_prim:
        if any(c in orig for c in "ßäöüÄÖÜ") or len(_GERMAN_WORDS.findall(orig)) >= 1:
            if len(_GERMAN_WORDS.findall(orig)) >= 1 or "ß" in orig:
                return "German"
        if any(c in orig for c in "ñÑ¡¿") or len(_SPANISH_WORDS.findall(orig)) >= 1:
            if "ñ" in orig.lower() or "¡" in orig or "¿" in orig or len(_SPANISH_WORDS.findall(orig)) >= 2:
                return "Spanish"
        if any(c in orig for c in "ãõÃÕ") or _PORTUGUESE_WORDS.search(orig):
            return "Portuguese"
        if _KOREAN_ROMAN.search(orig):
            return "Korean"
        if _JAPANESE_ROMAN.search(orig):
            return "Japanese"
        if len(_ITALIAN_WORDS.findall(orig)) >= 1 and any(w in orig.lower() for w in ("il ", "lo ", "gli ", "della ", "c'era", "vita", "amore")):
            return "Italian"
        if any(c in orig for c in "éèêëàâçôùûœÉÈÊÀÇ") or _FRENCH_WORDS.search(orig):
            return "French"
        if _SPANISH_WORDS.search(orig):
            return "Spanish"
        if _ITALIAN_WORDS.search(orig):
            return "Italian"
        return "Other"

    return "English"
