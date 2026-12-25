"""Persian legal-text normalization and conservative statutory-reference extraction."""
import re
import unicodedata

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHARACTERS = str.maketrans({"ي":"ی", "ى":"ی", "ك":"ک", "ۀ":"ه", "ة":"ه", "ؤ":"و", "إ":"ا", "أ":"ا"})
_CITATION = re.compile(
    r"(?P<kind>مواد|ماده|تبصره|بند|جزء|اصول|اصل)\s*"
    r"(?P<number>\d+(?:\s*(?:و|،|-)\s*\d+)*)"
    r"(?:\s*(?P<suffix>مکرر|الحاقی|اصلاحی))?"
)
_LAW = re.compile(r"(?:قانون|آیین\s*نامه|تصویب\s*نامه|بخشنامه|مقررات)\s*[^،؛.\n]{2,100}")

def normalize_persian(text):
    """Normalize common Arabic/Persian letter and digit variants for matching."""
    value = unicodedata.normalize("NFKC", text or "").translate(_DIGITS).translate(_CHARACTERS)
    value = value.replace("ـ", "").replace("\u200c", " ").replace("\u200f", "").replace("\u200e", "")
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip().casefold()

def extract_legal_references(text):
    """Extract candidate references; extraction is not legal verification."""
    source = (text or "").translate(_DIGITS).translate(_CHARACTERS)
    refs, seen = [], set()
    for match in _CITATION.finditer(source):
        before = source[max(0, match.start()-120):match.start()]
        after = source[match.end():match.end()+160]
        preceding_laws = list(_LAW.finditer(before))
        previous = preceding_laws[-1] if preceding_laws else None
        following = _LAW.search(after)
        previous_distance = len(before) - previous.end() if previous else None
        following_distance = following.start() if following else None
        if previous and (not following or previous_distance <= following_distance):
            law = previous.group(0).strip()
        elif following:
            law = following.group(0).strip()
        else:
            law = ""
        kind = match.group("kind")
        number_expression = match.group("number")
        number_parts = [re.sub(r"\s+", "", part)
                        for part in re.split(r"\s*(?:و|،)\s*", number_expression)]
        suffix = match.group("suffix") or ""
        context = source[max(0, match.start()-80):min(len(source), match.end()+120)].strip()
        for number in number_parts:
            if not number.isdigit():
                continue
            citation = f"{kind} {number} {suffix}".strip()
            key = (kind, number, suffix, normalize_persian(law))
            if key in seen:
                continue
            seen.add(key)
            refs.append({
                "reference_type": kind,
                "reference_number": number,
                "reference_suffix": suffix,
                "law_name": law,
                "citation_text": citation + (f" {law}" if law else ""),
                "context": context,
            })
    return refs
