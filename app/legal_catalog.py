"""Conservative exact-alias catalog for identifying legal-instrument titles.

A catalog match identifies a title only. It does not verify enactment, amendments,
repeal, current force, or the official text.
"""
from .legal_text import normalize_persian

CATALOG_VERSION = "2026-12-25.1"

_INSTRUMENTS = [
    ("قانون مدنی", ["قانون مدنی"]),
    ("قانون آیین دادرسی دادگاه‌های عمومی و انقلاب در امور مدنی",
     ["قانون آیین دادرسی مدنی", "قانون آیین دادرسی دادگاه های عمومی و انقلاب در امور مدنی",
      "قانون آیین دادرسی دادگاههای عمومی و انقلاب در امور مدنی"]),
    ("قانون مجازات اسلامی", ["قانون مجازات اسلامی"]),
    ("قانون آیین دادرسی کیفری", ["قانون آیین دادرسی کیفری"]),
    ("قانون اجرای احکام مدنی", ["قانون اجرای احکام مدنی"]),
    ("قانون ثبت اسناد و املاک", ["قانون ثبت اسناد و املاک"]),
    ("قانون تجارت", ["قانون تجارت"]),
    ("قانون مسئولیت مدنی", ["قانون مسئولیت مدنی"]),
    ("قانون دیوان عدالت اداری", ["قانون دیوان عدالت اداری"]),
    ("قانون شهرداری", ["قانون شهرداری"]),
    ("قانون کار", ["قانون کار"]),
    ("قانون اساسی جمهوری اسلامی ایران", ["قانون اساسی", "قانون اساسی جمهوری اسلامی ایران"]),
]

_ALIAS_INDEX = {}
for canonical, aliases in _INSTRUMENTS:
    for alias in [canonical, *aliases]:
        key = normalize_persian(alias)
        _ALIAS_INDEX.setdefault(key, set()).add(canonical)


def resolve_law_title(extracted_title):
    """Resolve exact normalized aliases; never infer a title by fuzzy similarity."""
    raw = (extracted_title or "").strip()
    if not raw:
        return {
            "canonical_law_title": "",
            "law_match_status": "unresolved",
            "law_match_method": "none",
            "law_source_status": "not_verified",
            "law_catalog_version": CATALOG_VERSION,
        }
    matches = sorted(_ALIAS_INDEX.get(normalize_persian(raw), set()))
    if len(matches) == 1:
        return {
            "canonical_law_title": matches[0],
            "law_match_status": "matched_catalog",
            "law_match_method": "exact_normalized_alias",
            "law_source_status": "not_verified",
            "law_catalog_version": CATALOG_VERSION,
        }
    if len(matches) > 1:
        return {
            "canonical_law_title": "",
            "law_match_status": "ambiguous",
            "law_match_method": "exact_normalized_alias_collision",
            "law_source_status": "not_verified",
            "law_catalog_version": CATALOG_VERSION,
        }
    return {
        "canonical_law_title": "",
        "law_match_status": "unresolved",
        "law_match_method": "no_exact_alias",
        "law_source_status": "not_verified",
        "law_catalog_version": CATALOG_VERSION,
    }
