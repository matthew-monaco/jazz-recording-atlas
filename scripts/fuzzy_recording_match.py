#!/usr/bin/env python3
"""Jazz-aware, evidence-weighted recording candidate generation.

The matcher is deliberately asymmetric about evidence quality: track-level artist
credits are stronger than release-level credits, explicit take conflicts are
hard stops, and uncertain metadata creates review candidates rather than merges.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any


TAKE_RE = re.compile(r"\b(?:take|tk)\s*[-#:]?\s*(\d+|[a-z])\b", re.I)
QUALIFIER_PATTERNS = {
    "live": re.compile(r"\b(?:live|concert|broadcast)\b", re.I),
    "studio": re.compile(r"\bstudio\b", re.I),
    "alternate": re.compile(r"\b(?:alternate|alt\.? take)\b", re.I),
    "rehearsal": re.compile(r"\brehearsal\b", re.I),
    "remix": re.compile(r"\bremix(?:ed)?\b", re.I),
    "radio_edit": re.compile(r"\bradio edit\b", re.I),
    "vocal": re.compile(r"\b(?:vocal|vocals|with vocals)\b", re.I),
    "instrumental": re.compile(r"\binstrumental\b", re.I),
    "mono": re.compile(r"\bmono\b", re.I),
    "stereo": re.compile(r"\bstereo\b", re.I),
}
NON_IDENTITY_ANNOTATIONS = re.compile(
    r"\b(?:remaster(?:ed)?|digitally remaster(?:ed)?|bonus track|"
    r"expanded edition|anniversary edition|deluxe edition)\b", re.I
)
TAKE_SUFFIX_RE = re.compile(r"\s*[-–—,:]?\s*(?:take|tk)\s*[-#:]?\s*(?:\d+|[a-z])\s*$", re.I)
VARIANT_SUFFIX_RE = re.compile(
    r"\s+[-–—:]\s*(?:alternate take|alt\.? take|live|studio|mono|stereo|"
    r"instrumental|vocal|remix|radio edit)\s*$", re.I
)


def normalize(value: str | None) -> str:
    """Normalize typography and punctuation, but do not erase meaningful words."""
    value = unicodedata.normalize("NFKD", str(value or "")).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _annotation_text(value: str) -> str:
    """Extract parenthetical/bracketed text for performance-qualifier inspection."""
    groups = re.findall(r"\(([^)]*)\)|\[([^]]*)\]", value or "")
    return " ".join(a or b for a, b in groups)


def _base_title(value: str | None) -> str:
    """Remove only known edition/performance annotations, not arbitrary subtitles."""
    raw = str(value or "")
    def remove(match: re.Match) -> str:
        note = match.group(1) or match.group(2) or ""
        if TAKE_RE.search(note) or NON_IDENTITY_ANNOTATIONS.search(note):
            return " "
        if any(pattern.search(note) for pattern in QUALIFIER_PATTERNS.values()):
            return " "
        return match.group(0)
    raw = re.sub(r"\(([^)]*)\)|\[([^]]*)\]", remove, raw)
    raw = NON_IDENTITY_ANNOTATIONS.sub(" ", raw)
    raw = TAKE_SUFFIX_RE.sub(" ", raw)
    raw = VARIANT_SUFFIX_RE.sub(" ", raw)
    normalized = normalize(raw)
    tokens = normalized.split()
    if len(tokens) > 1 and tokens[0] in {"the", "a", "an"}:
        normalized = " ".join(tokens[1:])
    return normalized


def _markers(record: dict[str, Any]) -> set[str]:
    title = str(record.get("title") or "")
    text = " ".join([title, str(record.get("disambiguation") or ""), str(record.get("notes") or "")])
    annotation = _annotation_text(title)
    search_text = (text + " " + annotation).casefold()
    found = {name for name, pattern in QUALIFIER_PATTERNS.items() if pattern.search(search_text)}
    take = TAKE_RE.search(search_text)
    if take:
        found.add("take:" + take.group(1).casefold())
    return found


def _qualifier_assessment(left: dict[str, Any], right: dict[str, Any]) -> tuple[str | None, list[str]]:
    a, b = _markers(left), _markers(right)
    take_a = {x for x in a if x.startswith("take:")}
    take_b = {x for x in b if x.startswith("take:")}
    if take_a and take_b and take_a != take_b:
        return "different_explicit_take_numbers", ["take_number_conflict"]
    for first, second in (("live", "studio"), ("vocal", "instrumental")):
        if first in a and second in b or second in a and first in b:
            return f"conflicting_{first}_{second}_markers", [f"{first}_{second}_conflict"]
    # Mono/stereo can be alternate mixes of the same performance; preserve as a
    # warning rather than treating it as a different take.
    warnings = []
    if ("mono" in a and "stereo" in b) or ("stereo" in a and "mono" in b):
        warnings.append("mono_stereo_mix_difference")
    identity_qualifiers = {"alternate", "rehearsal", "remix", "radio_edit"}
    qa, qb = a & identity_qualifiers, b & identity_qualifiers
    if qa != qb and (qa or qb):
        warnings.append("performance_qualifier_not_confirmed_on_both_sources")
    if a != b and (a or b):
        warnings.append("performance_qualifier_metadata_incomplete")
    return None, warnings


def performance_conflict(left: dict[str, Any], right: dict[str, Any]) -> str | None:
    """Backward-compatible accessor for hard identity conflicts only."""
    return _qualifier_assessment(left, right)[0]


def _artist_names(record: dict[str, Any]) -> set[str]:
    values = record.get("artists") or record.get("artistCredits") or []
    result = set()
    generic_ensemble_terms = {
        "the", "artist", "musician", "quintet", "quartet", "trio", "duo",
        "orchestra", "band", "ensemble", "group",
    }
    for item in values:
        name = item if isinstance(item, str) else (
            item.get("credited_name") or item.get("anv") or item.get("name") or ""
        )
        tokens = [
            token for token in normalize(name).split()
            if token not in generic_ensemble_terms
        ]
        normalized = " ".join(tokens)
        if normalized and any(len(token) >= 3 for token in tokens):
            result.add(normalized)
    return result


def _artist_score(left: dict[str, Any], right: dict[str, Any]) -> float:
    a, b = _artist_names(left), _artist_names(right)
    if not a or not b:
        return 0.0
    best = 0.0
    for x in a:
        for y in b:
            tx, ty = set(x.split()), set(y.split())
            token = len(tx & ty) / max(len(tx), len(ty))
            sorted_tokens = SequenceMatcher(None, " ".join(sorted(tx)), " ".join(sorted(ty))).ratio()
            containment = (
                len(tx & ty) / min(len(tx), len(ty))
                if min(len(tx), len(ty)) >= 2 else 0.0
            )
            # Handles common credited ensemble extensions (e.g. leader vs leader
            # quintet) while refusing to treat one shared surname as a full match.
            best = max(best, token, containment, sorted_tokens,
                       SequenceMatcher(None, x, y).ratio())
    return best


def _title_score(left: str, right: str) -> float:
    a, b = _base_title(left), _base_title(right)
    if not a or not b:
        return 0.0
    ta, tb = a.split(), b.split()
    token = len(set(ta) & set(tb)) / max(len(set(ta)), len(set(tb)))
    sorted_token = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    character = SequenceMatcher(None, a, b).ratio()
    return max(token, sorted_token, character)


def _duration_delta(left: dict[str, Any], right: dict[str, Any]) -> int | None:
    a = left.get("duration_ms", left.get("durationMs"))
    b = right.get("duration_ms", right.get("durationMs"))
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or a <= 0 or b <= 0:
        return None
    return int(abs(a - b))


def _duration_tolerance(left: dict[str, Any], right: dict[str, Any]) -> int:
    a = left.get("duration_ms", left.get("durationMs")) or 0
    b = right.get("duration_ms", right.get("durationMs")) or 0
    # Discogs commonly stores whole seconds; MusicBrainz can store milliseconds.
    # Allow a few seconds of indexing/rounding drift, but cap the tolerance so long
    # tracks do not get a permissive percentage window.
    return max(4000, min(10000, int(max(a, b) * 0.015)))


def _recording_date_conflict(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Return a conflict signal; dates are not hard identity exclusions."""
    from calendar import monthrange
    from datetime import date

    def interval(record: dict[str, Any]):
        raw = record.get("recordingDate") or record.get("recording_date")
        if isinstance(raw, dict):
            raw = raw.get("value")
        raw = str(raw or "").strip()
        try:
            parts = [int(part) for part in raw.split("-")]
            if len(parts) == 1:
                return date(parts[0], 1, 1), date(parts[0], 12, 31)
            if len(parts) == 2:
                year, month = parts
                return date(year, month, 1), date(year, month, monthrange(year, month)[1])
            if len(parts) == 3:
                exact = date(parts[0], parts[1], parts[2])
                return exact, exact
        except (ValueError, TypeError):
            return None
        return None

    a, b = interval(left), interval(right)
    return bool(a and b and max(a[0], b[0]) > min(a[1], b[1]))


def score_pair(
    left: dict[str, Any],
    right: dict[str, Any],
    duration_tolerance_ms: int | None = None,
    duration_variant_tolerance_ms: int = 30000,
) -> dict[str, Any]:
    """Return transparent scores and a conservative, review-oriented classification."""
    conflict, qualifier_warnings = _qualifier_assessment(left, right)
    title = _title_score(left.get("title", ""), right.get("title", ""))
    artist = _artist_score(left, right)
    delta = _duration_delta(left, right)
    tolerance = duration_tolerance_ms if duration_tolerance_ms is not None else _duration_tolerance(left, right)
    duration_ok = delta is not None and delta <= tolerance
    duration_score = max(0.0, 1 - delta / tolerance) if duration_ok and tolerance else 0.0
    date_conflict = _recording_date_conflict(left, right)
    scope = "release_fallback" if (
        left.get("artist_credit_scope") == "release_fallback"
        or right.get("artist_credit_scope") == "release_fallback"
    ) else "track"
    # Album-level artist credits are weak evidence for an individual track.
    title_threshold = 0.97 if scope == "release_fallback" else 0.86
    artist_threshold = 0.97 if scope == "release_fallback" else 0.82
    evidence = []
    base_title_exact = _base_title(left.get("title")) == _base_title(right.get("title"))
    if title >= title_threshold:
        evidence.append("normalized_base_title_exact" if base_title_exact else "fuzzy_title")
    if artist >= artist_threshold:
        evidence.append("artist_credit_similarity")
    if duration_ok:
        evidence.append("duration_within_tolerance")
    elif delta is not None:
        evidence.append("duration_difference_outside_tolerance")
    if qualifier_warnings:
        evidence.extend(qualifier_warnings)
    if date_conflict:
        evidence.append("recording_date_conflict_requires_source_review")
    if conflict:
        classification = "excluded_performance_conflict"
    elif title >= title_threshold and artist >= artist_threshold and duration_ok:
        classification = (
            "high_confidence_candidate"
            if scope == "track" and not qualifier_warnings and not date_conflict
            else "review_candidate"
        )
    elif title >= title_threshold and artist >= artist_threshold and delta is None:
        classification = "review_candidate_missing_duration"
    elif (
        title >= title_threshold and artist >= artist_threshold
        and delta is not None and delta <= duration_variant_tolerance_ms
    ):
        classification = "review_candidate_duration_variant"
    elif title >= title_threshold and artist >= artist_threshold and duration_ok:
        classification = "review_candidate"
    else:
        classification = "not_candidate"
    combined = 0.52 * title + 0.33 * artist + 0.15 * duration_score
    if scope == "release_fallback":
        combined *= 0.90
    if qualifier_warnings:
        combined *= 0.92
    if date_conflict:
        combined *= 0.85
    return {
        "classification": classification,
        "score": round(combined, 4),
        "titleSimilarity": round(title, 4),
        "artistSimilarity": round(artist, 4),
        "artistCreditScope": scope,
        "durationDifferenceMs": delta,
        "durationToleranceMs": tolerance,
        "evidence": evidence,
        "exclusionReason": conflict,
        "mergeEligible": False,
    }


def _blocking_keys(record: dict[str, Any]) -> set[str]:
    title = _base_title(record.get("title"))
    tokens = set(title.split())
    keys = {"w:" + token for token in tokens if len(token) >= 3}
    for token in tokens:
        keys.update("g:" + token[i:i + 3] for i in range(max(0, len(token) - 2)))
    # Very short titles have too little character evidence; use distinctive artist
    # tokens as a secondary block, never common initials or articles.
    for artist in _artist_names(record):
        for token in artist.split():
            if len(token) >= 5:
                keys.add("a:" + token)
    return keys


def candidate_pairs(left_records: list[dict[str, Any]], right_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare likely cross-catalogue pairs using title and artist blocking."""
    blocks: dict[str, list[dict[str, Any]]] = {}
    for record in right_records:
        for key in _blocking_keys(record):
            blocks.setdefault(key, []).append(record)
    output, seen = [], set()
    for left in left_records:
        pool = {}
        for key in _blocking_keys(left):
            bucket = blocks.get(key, ())
            limit = 2000 if key.startswith("a:") else 500
            if len(bucket) <= limit:
                for right in bucket:
                    pool[right.get("id", id(right))] = right
        for right in pool.values():
            pair_key = (str(left.get("id")), str(right.get("id")))
            if pair_key in seen:
                continue
            seen.add(pair_key)
            result = score_pair(left, right)
            if result["classification"] in {
                "high_confidence_candidate", "review_candidate",
                "review_candidate_missing_duration", "review_candidate_duration_variant",
            }:
                output.append({
                    "leftId": left.get("id"), "rightId": right.get("id"),
                    "leftTitle": left.get("title"), "rightTitle": right.get("title"),
                    **result,
                })
    return sorted(output, key=lambda row: (-row["score"], str(row["leftId"]), str(row["rightId"])))
