#!/usr/bin/env python3
"""Evidence-weighted fuzzy matching for recording identities across catalogues.

This module proposes candidates; it does not merge records. Explicit performance
markers and incompatible known session dates are hard exclusions.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any


PERFORMANCE_MARKERS = {
    "live": {"live", "concert", "broadcast"},
    "studio": {"studio"},
    "rehearsal": {"rehearsal"},
    "alternate": {"alternate", "alt take"},
    "take_1": {"take 1", "tk 1"},
    "take_2": {"take 2", "tk 2"},
    "mono": {"mono"},
    "stereo": {"stereo"},
    "vocal": {"vocal", "vocals"},
    "instrumental": {"instrumental"},
    "remix": {"remix", "remixed"},
    "radio_edit": {"radio edit"},
}


def normalize(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", str(value or "")).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\([^)]*\)", " ", value)
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _markers(record: dict[str, Any]) -> set[str]:
    text = " ".join(str(record.get(field) or "") for field in ("title", "disambiguation", "notes")).casefold()
    found = set()
    for marker, variants in PERFORMANCE_MARKERS.items():
        if any(re.search(r"(?<![a-z0-9])" + re.escape(v) + r"(?![a-z0-9])", text) for v in variants):
            found.add(marker)
    take = re.search(r"\b(?:take|tk)\s*[-#:]?\s*(\d+|[a-z])\b", text)
    if take:
        found.add("take:" + take.group(1))
    return found


def performance_conflict(left: dict[str, Any], right: dict[str, Any]) -> str | None:
    a, b = _markers(left), _markers(right)
    # Contradictory explicit markers must never be hidden by a high aggregate score.
    for first, second in (("mono", "stereo"), ("vocal", "instrumental"), ("live", "studio")):
        if first in a and second in b or second in a and first in b:
            return f"conflicting_{first}_{second}_markers"
    take_a = {x for x in a if x.startswith("take:")}
    take_b = {x for x in b if x.startswith("take:")}
    if take_a and take_b and take_a != take_b:
        return "different_explicit_take_numbers"
    if a and b and a.isdisjoint(b) and (a & {"alternate", "rehearsal", "remix"}) != (b & {"alternate", "rehearsal", "remix"}):
        return "conflicting_performance_qualifiers"
    if a != b and (a or b):
        # Unmarked vs marked is a review hold, not a candidate for automatic linking.
        return "incomplete_performance_qualifier_agreement"
    return None


def _artist_names(record: dict[str, Any]) -> set[str]:
    values = record.get("artists") or record.get("artistCredits") or []
    result = set()
    for item in values:
        name = item if isinstance(item, str) else item.get("name") or item.get("credited_name") or ""
        normalized = normalize(name)
        if normalized and any(len(token) >= 4 for token in normalized.split()):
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
            best = max(best, token, SequenceMatcher(None, x, y).ratio(),
                          SequenceMatcher(None, " ".join(sorted(tx)), " ".join(sorted(ty))).ratio())
    return best


def _title_score(left: str, right: str) -> float:
    a, b = normalize(left), normalize(right)
    if not a or not b:
        return 0.0
    ta, tb = set(a.split()), set(b.split())
    token = len(ta & tb) / max(len(ta), len(tb))
    return max(token, SequenceMatcher(None, a, b).ratio())


def _duration_delta(left: dict[str, Any], right: dict[str, Any]) -> int | None:
    a = left.get("duration_ms", left.get("durationMs"))
    b = right.get("duration_ms", right.get("durationMs"))
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return None
    return int(abs(a - b))


def _recording_dates_compatible(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Compare known recording dates at their supplied year/month/day precision."""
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
    return not a or not b or max(a[0], b[0]) <= min(a[1], b[1])


def score_pair(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Return transparent scores and a conservative candidate classification."""
    conflict = performance_conflict(left, right)
    if not conflict and not _recording_dates_compatible(left, right):
        conflict = "incompatible_known_recording_dates"
    title = _title_score(left.get("title", ""), right.get("title", ""))
    artist = _artist_score(left, right)
    delta = _duration_delta(left, right)
    duration_limit = max(5000, int(max(
        left.get("duration_ms", left.get("durationMs")) or 0,
        right.get("duration_ms", right.get("durationMs")) or 0,
    ) * 0.02))
    duration_score = (max(0.0, 1 - delta / duration_limit) if delta is not None and duration_limit else 0.0)
    signals = []
    if title >= 0.86: signals.append("fuzzy_title")
    if artist >= 0.82: signals.append("fuzzy_artist_credit")
    if delta is not None and delta <= duration_limit: signals.append("duration_within_tolerance")
    if normalize(left.get("title")) == normalize(right.get("title")): signals.append("normalized_title_exact")
    if conflict:
        classification = "excluded_performance_conflict"
    elif title >= 0.94 and artist >= 0.90 and delta is not None and delta <= duration_limit:
        classification = "high_confidence_candidate"
    elif title >= 0.86 and artist >= 0.82 and delta is not None and delta <= duration_limit:
        classification = "review_candidate"
    elif title >= 0.94 and artist >= 0.90 and delta is None:
        classification = "review_candidate_missing_duration"
    else:
        classification = "not_candidate"
    # Scores aid sorting only. They never imply permission to merge.
    combined = 0.50 * title + 0.35 * artist + 0.15 * duration_score
    return {
        "classification": classification,
        "score": round(combined, 4),
        "titleSimilarity": round(title, 4),
        "artistSimilarity": round(artist, 4),
        "durationDifferenceMs": delta,
        "durationToleranceMs": duration_limit,
        "evidence": signals,
        "exclusionReason": conflict,
        "mergeEligible": False,
    }


def candidate_pairs(left_records: list[dict[str, Any]], right_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare two catalogues using title-token/trigram blocking, not a full cross join."""
    blocks: dict[str, list[dict[str, Any]]] = {}
    for record in right_records:
        title = normalize(record.get("title"))
        tokens = set(title.split())
        keys = {"w:" + t for t in tokens if len(t) > 2}
        for token in tokens:
            keys.update("g:" + token[i:i + 3] for i in range(max(0, len(token) - 2)))
        for key in keys:
            blocks.setdefault(key, []).append(record)
    output, seen = [], set()
    for left in left_records:
        title = normalize(left.get("title"))
        tokens = set(title.split())
        keys = {"w:" + t for t in tokens if len(t) > 2}
        for token in tokens:
            keys.update("g:" + token[i:i + 3] for i in range(max(0, len(token) - 2)))
        pool = {}
        for key in keys:
            if len(blocks.get(key, ())) <= 500:
                for right in blocks.get(key, ()):
                    pool[right.get("id", id(right))] = right
        for right in pool.values():
            pair_key = (str(left.get("id")), str(right.get("id")))
            if pair_key in seen:
                continue
            seen.add(pair_key)
            result = score_pair(left, right)
            if result["classification"] in {"high_confidence_candidate", "review_candidate", "review_candidate_missing_duration"}:
                output.append({"leftId": left.get("id"), "rightId": right.get("id"),
                               "leftTitle": left.get("title"), "rightTitle": right.get("title"), **result})
    return sorted(output, key=lambda row: (-row["score"], str(row["leftId"]), str(row["rightId"])))
