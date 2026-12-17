"""Conservative normalization helpers for recording identity candidates."""
from __future__ import annotations
import re
import unicodedata
from difflib import SequenceMatcher

def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.casefold().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())

def duration_compatible(left_ms: int | None, right_ms: int | None, tolerance_ms: int = 5000) -> bool:
    return left_ms is None or right_ms is None or abs(left_ms - right_ms) <= tolerance_ms

def candidate_score(title_a: str, title_b: str, duration_a: int | None = None, duration_b: int | None = None) -> float:
    title_score = SequenceMatcher(None, normalize_text(title_a), normalize_text(title_b)).ratio()
    duration_score = 0.5 if duration_a is None or duration_b is None else max(0.0, 1.0 - abs(duration_a-duration_b)/15000)
    return round(title_score * 0.75 + duration_score * 0.25, 4)
