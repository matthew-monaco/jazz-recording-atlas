#!/usr/bin/env python3
"""Generate pairwise, take-aware duplicate candidates; never merges automatically."""
from __future__ import annotations
import argparse, json, re, sys, unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.fuzzy_recording_match import performance_conflict, score_pair

TAKE_PATTERNS = (
    re.compile(r"\b(?:take|tk)\s*[-#:]?\s*(\d+|[a-z])\b", re.I),
    re.compile(r"\b(alternate|alt\.?)\s+take\b", re.I),
    re.compile(r"\b(?:live|studio|broadcast|rehearsal)\b", re.I),
    re.compile(r"\b(?:mono|stereo|vocal|instrumental)\b", re.I),
    re.compile(r"\b(?:remix(?:ed)?|radio\s+edit|extended\s+(?:mix|version)|single\s+version|album\s+version)\b", re.I),
)

def key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()

def artists(record: dict) -> set[str]:
    return {key(a.get("name", "")) for a in record.get("artistCredits", []) if key(a.get("name", ""))}

def identifiers(record: dict) -> dict[str, set[str]]:
    result = defaultdict(set)
    for item in record.get("externalIdentifiers", []):
        namespace, value = item.get("namespace"), item.get("value")
        if namespace and value:
            result[namespace].add(value)
    return result

def release_date(record: dict) -> str | None:
    value = (record.get("earliestReleaseDate") or {}).get("value")
    if not value:
        return None
    try:
        date.fromisoformat(value if len(value) == 10 else value + "-01-01" if len(value) == 4 else value + "-01")
        return value
    except ValueError:
        return None

def recording_dates_compatible(left: dict, right: dict) -> bool:
    """Compare partial dates by the calendar interval each value represents."""
    def interval(record: dict):
        raw = str((record.get("recordingDate") or {}).get("value") or "").strip()
        try:
            parts = [int(part) for part in raw.split("-")]
            if len(parts) == 1 and 1 <= parts[0] <= 9998:
                return date(parts[0], 1, 1), date(parts[0], 12, 31)
            if len(parts) == 2 and 1 <= parts[1] <= 12:
                year, month = parts
                return date(year, month, 1), date(year, month, __import__("calendar").monthrange(year, month)[1])
            if len(parts) == 3:
                exact = date(parts[0], parts[1], parts[2])
                return exact, exact
        except (ValueError, TypeError):
            return None
        return None

    left_interval, right_interval = interval(left), interval(right)
    return (
        not left_interval or not right_interval
        or max(left_interval[0], right_interval[0]) <= min(left_interval[1], right_interval[1])
    )


def take_signals(record: dict) -> set[str]:
    """Extract only explicit performance/session distinctions, not inferred takes."""
    fields = [record.get("title", ""), record.get("disambiguation", ""), record.get("notes", "")]
    signals = set()
    for field in fields:
        value = str(field or "")
        for pattern in TAKE_PATTERNS:
            for match in pattern.finditer(value):
                signals.add(key(match.group(0)))
    return signals

def contradiction(left: dict, right: dict) -> str | None:
    """Only explicit, incompatible performance identities are hard exclusions."""
    return performance_conflict(left, right)

def artist_names(record: dict) -> set[str]:
    return {str(a.get("name", "")).strip() for a in record.get("artistCredits", []) if str(a.get("name", "")).strip()}


def _distinctive_artist_name(value: str) -> bool:
    """Reject initials and very short one-token credits as fuzzy identity evidence."""
    tokens = key(value).split()
    return bool(tokens) and any(len(token) >= 4 for token in tokens)


def _artist_name_pair_score(left: str, right: str) -> float:
    ka, kb = key(left), key(right)
    if not ka or not kb or not _distinctive_artist_name(left) or not _distinctive_artist_name(right):
        return 0.0
    ta, tb = set(ka.split()), set(kb.split())
    token_score = len(ta & tb) / max(len(ta), len(tb))
    sorted_score = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    containment = len(ta & tb) / min(len(ta), len(tb)) if min(len(ta), len(tb)) >= 2 else 0.0
    return max(token_score, sorted_score, containment, SequenceMatcher(None, ka, kb).ratio())


def artist_similarity(left: dict, right: dict) -> float:
    """Compare names with spelling, order, and leader/ensemble-credit variants."""
    return max(
        (_artist_name_pair_score(a, b) for a in artist_names(left) for b in artist_names(right)),
        default=0.0,
    )


def best_artist_match(left: dict, right: dict) -> dict | None:
    """Return the strongest explicit artist-name comparison for human review."""
    best = None
    for a in sorted(artist_names(left)):
        for b in sorted(artist_names(right)):
            score = _artist_name_pair_score(a, b)
            if score <= 0:
                continue
            if best is None or score > best["similarity"]:
                best = {"left": a, "right": b, "similarity": round(score, 4)}
    return best


def title_similarity(left: str, right: str) -> float:
    """Score track-title variants while ignoring benign mastering suffixes.

    Performance qualifiers such as live, studio, rehearsal, and take numbers
    remain intact and are independently protected by contradiction checks.
    """
    ignored_edition_terms = {"remaster", "remastered"}
    a = " ".join(token for token in key(left).split() if token not in ignored_edition_terms)
    b = " ".join(token for token in key(right).split() if token not in ignored_edition_terms)
    if not a or not b:
        return 0.0
    ta, tb = set(a.split()), set(b.split())
    token_score = len(ta & tb) / max(len(ta), len(tb))
    return max(token_score, SequenceMatcher(None, a, b).ratio())


def shared_release_track_positions(left: dict, right: dict) -> list[dict]:
    """Find independent appearances where both IDs claim the same release track."""
    def positions(record: dict) -> dict[tuple[str, str], dict]:
        result = {}
        for appearance in record.get("releaseAppearances", []):
            release_id = appearance.get("releaseId")
            track_position = appearance.get("position")
            if track_position is None:
                disc = appearance.get("discNumber", 1)
                track = appearance.get("trackNumber")
                track_position = f"{disc}:{track}" if track is not None else None
            if release_id and track_position is not None:
                key_value = (str(release_id), str(track_position))
                result[key_value] = appearance
        return result

    a, b = positions(left), positions(right)
    shared = []
    for release_id, position in sorted(set(a) & set(b)):
        shared.append({
            "releaseId": release_id,
            "position": position,
            "leftTrackTitle": a[(release_id, position)].get("trackTitle"),
            "rightTrackTitle": b[(release_id, position)].get("trackTitle"),
        })
    return shared


def fuzzy_candidate_pairs(records: list[dict], duration_tolerance: int = 3) -> list[dict]:
    """Find jazz-aware review candidates; qualifiers/date disagreements stay visible."""
    valid = [r for r in records if r.get("id") and r.get("title")]
    token_index = defaultdict(list)
    for record in valid:
        tokens = {token for token in key(record["title"]).split()
                  if len(token) > 2 and token not in {"the", "and", "from", "with"}}
        blocking_keys = set()
        for token in tokens:
            blocking_keys.add("w:" + token)
            blocking_keys.update("g:" + token[i:i + 3] for i in range(len(token) - 2))
        for block_key in blocking_keys:
            token_index[block_key].append(record)

    pairs = {}
    for group in token_index.values():
        if len(group) > 250:
            continue
        for i, left in enumerate(group):
            for right in group[i + 1:]:
                ids = tuple(sorted((left["id"], right["id"])))
                if ids in pairs:
                    continue
                shared_positions = shared_release_track_positions(left, right)
                ld, rd = left.get("durationSeconds"), right.get("durationSeconds")
                has_durations = isinstance(ld, (int, float)) and isinstance(rd, (int, float))
                if not has_durations and not shared_positions:
                    continue
                left_match = {
                    "id": left["id"], "title": left["title"],
                    "disambiguation": left.get("disambiguation"),
                    "notes": left.get("notes"),
                    "duration_ms": int(ld * 1000) if has_durations else None,
                    "recording_date": left.get("recordingDate"),
                    "artists": [a.get("name", "") for a in left.get("artistCredits", [])],
                }
                right_match = {
                    "id": right["id"], "title": right["title"],
                    "disambiguation": right.get("disambiguation"),
                    "notes": right.get("notes"),
                    "duration_ms": int(rd * 1000) if has_durations else None,
                    "recording_date": right.get("recordingDate"),
                    "artists": [a.get("name", "") for a in right.get("artistCredits", [])],
                }
                result = score_pair(
                    left_match, right_match,
                    duration_tolerance_ms=duration_tolerance * 1000,
                    duration_variant_tolerance_ms=duration_tolerance * 1000,
                )
                allowed_classes = {"high_confidence_candidate", "review_candidate"}
                if shared_positions:
                    allowed_classes.add("review_candidate_missing_duration")
                if result["classification"] not in allowed_classes:
                    continue
                evidence = []
                if "fuzzy_title" in result["evidence"]:
                    evidence.append("fuzzy_title_similarity")
                else:
                    evidence.append("normalized_title")
                if "artist_credit_similarity" in result["evidence"]:
                    evidence.append("artist_name_similarity")
                if "duration_within_tolerance" in result["evidence"]:
                    evidence.append("close_duration")
                if shared_positions:
                    evidence.append("same_release_track_position")
                evidence.extend(
                    item for item in result["evidence"]
                    if item not in {
                        "fuzzy_title", "normalized_base_title_exact",
                        "artist_credit_similarity", "duration_within_tolerance",
                    }
                )
                pairs[ids] = {
                    "recordingIds": list(ids),
                    "normalizedTitle": key(left["title"]),
                    "titleVariants": {left["id"]: left["title"], right["id"]: right["title"]},
                    "sharedArtists": sorted(artists(left) & artists(right)),
                    "bestArtistNameMatch": best_artist_match(left, right),
                    "titleSimilarity": result["titleSimilarity"],
                    "artistSimilarity": result["artistSimilarity"],
                    "durationDifferenceSeconds": (
                        round(result["durationDifferenceMs"] / 1000, 3)
                        if result["durationDifferenceMs"] is not None else None
                    ),
                    "sharedReleaseTrackPositions": shared_positions,
                    "evidence": list(dict.fromkeys(evidence)),
                    "classification": "fuzzy_review_candidate",
                    "matchClassification": result["classification"],
                    "recordingDateConflict": "recording_date_conflict_requires_source_review" in result["evidence"],
                    "performanceWarnings": [
                        item for item in result["evidence"]
                        if item.endswith("_difference") or item.startswith("performance_")
                        or item.endswith("_incomplete")
                    ],
                    "score": result["score"],
                    "mergeEligible": False,
                }
    return sorted(pairs.values(), key=lambda item: (item["normalizedTitle"], item["recordingIds"]))


def candidate_pairs(records: list[dict], duration_tolerance: int = 3) -> list[dict]:
    """Return independent pairs. Never turn a connected component into an equivalence class."""
    valid = [r for r in records if r.get("id") and r.get("title")]
    by_title = defaultdict(list)
    for r in valid:
        normalized = key(r["title"])
        if normalized:
            by_title[normalized].append(r)
    pairs = {}
    for normalized, group in by_title.items():
        for i, left in enumerate(group):
            for right in group[i + 1:]:
                conflict = contradiction(left, right)
                if conflict:
                    continue
                shared_artists = artists(left) & artists(right)
                ld, rd = left.get("durationSeconds"), right.get("durationSeconds")
                if (shared_artists and isinstance(ld, (int, float)) and
                    isinstance(rd, (int, float)) and abs(ld-rd) <= duration_tolerance):
                    ids = tuple(sorted((left["id"], right["id"])))
                    left_match = {
                        "title": left["title"], "disambiguation": left.get("disambiguation"),
                        "notes": left.get("notes"), "duration_ms": int(ld * 1000),
                        "recording_date": left.get("recordingDate"),
                        "artists": [a.get("name", "") for a in left.get("artistCredits", [])],
                    }
                    right_match = {
                        "title": right["title"], "disambiguation": right.get("disambiguation"),
                        "notes": right.get("notes"), "duration_ms": int(rd * 1000),
                        "recording_date": right.get("recordingDate"),
                        "artists": [a.get("name", "") for a in right.get("artistCredits", [])],
                    }
                    result = score_pair(
                        left_match, right_match,
                        duration_tolerance_ms=duration_tolerance * 1000,
                        duration_variant_tolerance_ms=duration_tolerance * 1000,
                    )
                    if result["classification"] not in {"high_confidence_candidate", "review_candidate"}:
                        continue
                    warnings = [
                        item for item in result["evidence"]
                        if item.endswith("_difference") or item.startswith("performance_")
                        or item.endswith("_incomplete")
                    ]
                    date_conflict = "recording_date_conflict_requires_source_review" in result["evidence"]
                    pairs[ids] = {
                        "recordingIds": list(ids), "normalizedTitle": normalized,
                        "sharedArtists": sorted(shared_artists),
                        "durationDifferenceSeconds": abs(ld-rd),
                        "evidence": [
                            "normalized_title", "shared_artist_credit", "close_duration",
                            *(["recording_date_conflict_requires_source_review"] if date_conflict else []),
                            *warnings,
                        ],
                        "classification": "review_candidate" if warnings or date_conflict else "likely_duplicate",
                        "titleSimilarity": result["titleSimilarity"],
                        "artistSimilarity": result["artistSimilarity"],
                        "score": result["score"],
                        "recordingDateConflict": date_conflict,
                        "performanceWarnings": warnings,
                        "mergeEligible": False,
                    }
    # Fuzzy title/artist comparisons widen the review queue only. They never
    # upgrade a pair to automatic-merge eligibility.
    for item in fuzzy_candidate_pairs(valid, duration_tolerance):
        ids = tuple(item["recordingIds"])
        pairs.setdefault(ids, item)

    # Exact identifiers are additional evidence, not an unconditional command
    # to merge: bad source data and take conflicts remain possible.
    indexed = defaultdict(list)
    for record in valid:
        for namespace, values in identifiers(record).items():
            if namespace in {"musicbrainz-recording", "isrc"}:
                for value in values:
                    indexed[(namespace, value)].append(record)
    for (namespace, value), group in indexed.items():
        for i, left in enumerate(group):
            for right in group[i + 1:]:
                if contradiction(left, right):
                    continue
                ids = tuple(sorted((left["id"], right["id"])))
                item = pairs.setdefault(ids, {
                    "recordingIds": list(ids), "normalizedTitle": key(left["title"]),
                    "sharedArtists": sorted(artists(left) & artists(right)),
                    "durationDifferenceSeconds": None, "evidence": [],
                    "classification": "strong_identifier_candidate", "mergeEligible": False,
                })
                item["evidence"].append("shared_" + namespace + "_identifier")
                ld, rd = left.get("durationSeconds"), right.get("durationSeconds")
                session_dates_agree = recording_dates_compatible(left, right)
                corroborated = (
                    namespace == "isrc"
                    and key(left.get("title", "")) == key(right.get("title", ""))
                    and bool(artists(left) & artists(right))
                    and isinstance(ld, (int, float)) and isinstance(rd, (int, float))
                    and abs(ld - rd) <= 2
                    and session_dates_agree
                )
                if corroborated:
                    item["evidence"].extend(["normalized_title", "shared_artist_credit", "close_duration"])
                    item["classification"] = "high_confidence_duplicate"
                    item["mergeEligible"] = True
                else:
                    # Identifier equality alone is strong evidence, not proof.
                    item["classification"] = "strong_identifier_candidate"
    return sorted(pairs.values(), key=lambda item: (item["normalizedTitle"], item["recordingIds"]))

def build_report(records: list[dict]) -> dict:
    lookup = {r["id"]: r for r in records if r.get("id")}
    pairs = candidate_pairs(records)
    # Pairwise review is intentional: A~B and B~C does not prove A=C.
    reviewed_pairs = []
    for pair in pairs:
        members = [lookup[rid] for rid in pair["recordingIds"]]
        dated = sorted(
            ((release_date(r), r["id"]) for r in members if release_date(r)),
            key=lambda item: (item[0], item[1]),
        )
        pair = dict(pair)
        can_suggest_canonical = (
            pair.get("classification") in {"likely_duplicate", "high_confidence_duplicate"}
            and not pair.get("recordingDateConflict")
            and not pair.get("performanceWarnings")
        )
        pair["suggestedCanonicalId"] = dated[0][1] if dated and can_suggest_canonical else None
        pair["earliestKnownReleaseDate"] = dated[0][0] if dated and can_suggest_canonical else None
        pair["members"] = [{
            "id": r["id"], "title": r["title"],
            "durationSeconds": r.get("durationSeconds"),
            "recordingDate": (r.get("recordingDate") or {}).get("value"),
            "recordingDatePrecision": (r.get("recordingDate") or {}).get("precision", "unknown"),
            "earliestReleaseDate": release_date(r),
            "artistCredits": [{
                "name": a.get("name"), "entityType": a.get("entityType"),
                "sourceStatus": a.get("sourceStatus"),
            } for a in r.get("artistCredits", [])],
            "performerCredits": [{
                "personId": c.get("personId"), "name": c.get("name"),
                "instruments": c.get("instruments", []),
                "sourceStatus": c.get("sourceStatus"),
                "sourceEvidence": c.get("sourceEvidence", []),
            } for c in r.get("credits", [])
                if c.get("creditType") in {"performer", "leader"}],
            "takeSignals": sorted(take_signals(r)),
            "externalIdentifiers": r.get("externalIdentifiers", []),
            "provenance": r.get("provenance", []),
            "releaseAppearances": [{
                "releaseId": a.get("releaseId"), "title": a.get("title"),
                "date": a.get("date"), "datePrecision": a.get("datePrecision"),
                "label": a.get("label"), "catalogNumber": a.get("catalogNumber"),
                "format": a.get("format"), "country": a.get("country"),
                "discNumber": a.get("discNumber"), "trackNumber": a.get("trackNumber"),
                "trackTitle": a.get("trackTitle"),
            } for a in r.get("releaseAppearances", [])],
            "disambiguation": r.get("disambiguation"),
        } for r in sorted(members, key=lambda r: (release_date(r) or "9999", r["id"]))]
        reviewed_pairs.append(pair)
    return {
        "candidatePairCount": len(reviewed_pairs),
        "candidateRecordingCount": len({rid for pair in reviewed_pairs for rid in pair["recordingIds"]}),
        "automaticMergesPerformed": 0,
        "policy": (
            "Pairwise review only; candidate links are not equivalence classes. "
            "Distinct takes, live/studio versions, and alternate performances remain separate. "
            "Exact shared MusicBrainz recording identifiers are strong identity evidence but "
            "must still be checked for contradictory take metadata. Confirmed duplicate releases "
            "share one canonical recording selected by earliest verified release; later release "
            "appearances remain attached as history. Likely matches are not merged."
        ),
        "pairs": reviewed_pairs,
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="src/recordings.json")
    parser.add_argument("--output", default="duplicate-candidates.json")
    args = parser.parse_args()
    records = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = build_report(records)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    classifications = Counter(pair["classification"] for pair in report["pairs"])
    print(
        f"Found {report['candidatePairCount']} pair candidates across "
        f"{report['candidateRecordingCount']} recordings; no merges performed."
    )
    for classification, count in sorted(classifications.items()):
        print(f"  {classification}: {count}")

if __name__ == "__main__":
    main()
