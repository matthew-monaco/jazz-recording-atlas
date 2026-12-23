#!/usr/bin/env python3
"""Build a bounded, field-specific queue for missing recording metadata.

This stage does not search sources itself. It creates the exact worklist that
source adapters consume, so later research is limited to missing or
unverified fields rather than re-fetching complete track records.
"""
from __future__ import annotations

import argparse
import json
import time
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_FIELD_BUDGET_SECONDS = 15.0
DEFAULT_TRACK_BUDGET_SECONDS = 45.0

# Field policy is deliberately explicit. Lyricist is conditional and is only
# queued when a source has affirmatively said that lyrics/lyricist apply.
FIELD_POLICY = {
    "duration": {"required": True, "priority": 1, "policy_field": "duration"},
    "composer": {"required": True, "priority": 1, "policy_field": "composerCredits"},
    "personnel": {"required": False, "priority": 2, "policy_field": "performerCredits"},
    "lyricist": {"required": False, "priority": 3, "policy_field": "lyricistCredits"},
    "recordingDate": {"required": False, "priority": 4, "policy_field": "recordingDate"},
}


def _status(value: Any) -> str:
    return str(value or "").strip().casefold()


def _credits_for(record: dict[str, Any], field: str) -> list[dict[str, Any]]:
    if field == "personnel":
        return [c for c in record.get("credits", []) or []
                if _status(c.get("role")) in {"performer", "instrumentalist", "conductor"}
                or c.get("instruments")]
    role = "composer" if field == "composer" else "lyricist"
    found = []
    for work in record.get("works", []) or []:
        found.extend(c for c in work.get("credits", []) or []
                     if _status(c.get("role")) == role)
    return found


def _has_field(record: dict[str, Any], field: str) -> bool:
    if field == "duration":
        return isinstance(record.get("durationSeconds"), (int, float)) and record["durationSeconds"] > 0
    if field == "recordingDate":
        return bool((record.get("recordingDate") or {}).get("value"))
    if field in {"composer", "personnel", "lyricist"}:
        return bool(_credits_for(record, field))
    return False


def _is_verified(record: dict[str, Any], field: str) -> bool:
    if field in {"duration", "recordingDate"}:
        value = record.get("durationSeconds") if field == "duration" else (record.get("recordingDate") or {}).get("value")
        assertions = [e for e in record.get("fieldEvidence", []) or []
                      if e.get("field") in ({ "duration", "duration_ms"} if field == "duration" else {"recording_date"})]
        if not assertions:
            return bool(value)
        return any(_status(e.get("status")) in {"verified", "accepted"} for e in assertions)
    credits = _credits_for(record, field)
    if not credits:
        return False
    return any(_status(c.get("sourceStatus")) in {"verified", "accepted"} for c in credits)


def _source_ids_for_field(record: dict[str, Any], field: str) -> set[str]:
    ids: set[str] = set()
    if field in {"composer", "personnel", "lyricist"}:
        for credit in _credits_for(record, field):
            for evidence in credit.get("sourceEvidence", []) or []:
                if evidence.get("sourceId"):
                    ids.add(str(evidence["sourceId"]))
    for evidence in record.get("fieldEvidence", []) or []:
        expected = {
            "duration": {"duration", "duration_ms"},
            "recordingDate": {"recording_date"},
            "composer": {"composer", "composer_credit", "work_credit"},
            "personnel": {"personnel", "performer", "instrument"},
            "lyricist": {"lyricist", "lyricist_credit"},
        }.get(field, set())
        if evidence.get("field") in expected and evidence.get("sourceId"):
            ids.add(str(evidence["sourceId"]))
    # The MusicBrainz release lookup is the first pass even where the exported
    # evidence model has no field-level assertion for a null field.
    if "MusicBrainz Core" in (record.get("provenance") or []):
        ids.add("musicbrainz-core")
    return ids


def _lyricist_applies(record: dict[str, Any]) -> bool:
    # Absence is not evidence of lyrics. Only explicit positive indicators
    # activate this field; instrumental pieces never get penalized.
    if record.get("lyricistExpected") is True:
        return True
    for work in record.get("works", []) or []:
        if work.get("lyricistExpected") is True or work.get("hasLyrics") is True:
            return True
    for evidence in record.get("wikipediaEvidence", []) or []:
        if evidence.get("lyricistExpected") is True or evidence.get("hasLyrics") is True:
            return True
    return False


def _next_sources(policy_module: Any, field: str, checked: set[str]) -> list[dict[str, Any]]:
    policy_field = FIELD_POLICY[field]["policy_field"]
    return policy_module.next_sources(policy_field, checked)


def build_gap_queue(
    records: list[dict[str, Any]],
    previous_state: dict[str, Any] | None = None,
    field_budget_seconds: float = DEFAULT_FIELD_BUDGET_SECONDS,
    track_budget_seconds: float = DEFAULT_TRACK_BUDGET_SECONDS,
) -> dict[str, Any]:
    from scripts import metadata_source_policy as policy_module

    previous_state = previous_state or {}
    prior_by_id = {str(item.get("recordingId")): item
                   for item in previous_state.get("tracks", []) or []}
    tracks = []
    totals = {"complete": 0, "partial": 0, "incomplete": 0, "queuedFields": 0}
    for record in records:
        recording_id = str(record.get("id") or record.get("title") or "unknown")
        prior = prior_by_id.get(recording_id, {})
        prior_attempts = prior.get("attempts", []) or []
        fields = []
        required_missing = []
        optional_missing = []
        for field, config in FIELD_POLICY.items():
            if field == "lyricist" and not _lyricist_applies(record):
                continue
            present = _has_field(record, field)
            verified = _is_verified(record, field)
            if present and verified:
                continue
            checked = _source_ids_for_field(record, field)
            checked.update(str(a.get("sourceId")) for a in prior_attempts
                           if a.get("field") == field and a.get("sourceId"))
            attempts = [a for a in prior_attempts if a.get("field") == field]
            timed_out = any(_status(a.get("outcome")) == "timeout" for a in attempts)
            fields.append({
                "field": field,
                "required": config["required"],
                "priority": config["priority"],
                "state": "needs_verification" if present else ("timed_out" if timed_out else "missing"),
                "present": present,
                "verified": verified,
                "fieldBudgetSeconds": field_budget_seconds,
                "attempts": attempts,
                "nextSources": _next_sources(policy_module, field, checked),
            })
            (required_missing if config["required"] else optional_missing).append(field)
        if required_missing:
            status = "incomplete"
        elif fields:
            status = "partial"
        else:
            status = "complete"
        totals[status] += 1
        totals["queuedFields"] += len(fields)
        tracks.append({
            "recordingId": recording_id,
            "title": record.get("title"),
            "album": record.get("groupName") or next((a.get("title") for a in record.get("releaseAppearances", []) or [] if a.get("title")), None),
            "status": status,
            "requiredMissingOrUnverified": required_missing,
            "optionalMissingOrUnverified": optional_missing,
            "trackBudgetSeconds": track_budget_seconds,
            "fields": sorted(fields, key=lambda f: (f["priority"], f["field"])),
            "attempts": prior_attempts,
        })
    return {
        "schemaVersion": 1,
        "policy": {
            "requiredFields": ["duration", "composer"],
            "conditionalFields": {"lyricist": "Only search when a source explicitly indicates lyrics/lyricist apply."},
            "optionalFields": ["personnel", "recordingDate"],
            "fieldBudgetSeconds": field_budget_seconds,
            "trackBudgetSeconds": track_budget_seconds,
            "timeoutMeaning": "A timeout is deferred work, not a negative search result. Preserve the attempt and retry later in a batch.",
            "sourceStrategy": "Only fields in this queue may be searched; each field advances independently through its own source priority.",
        },
        "totals": totals,
        "tracks": tracks,
    }


class SearchBudget:
    """Monotonic per-track/per-field budget helper for future source adapters."""

    def __init__(self, track_seconds: float = DEFAULT_TRACK_BUDGET_SECONDS,
                 field_seconds: float = DEFAULT_FIELD_BUDGET_SECONDS,
                 clock=time.monotonic):
        self.clock = clock
        self.track_deadline = clock() + max(0.0, track_seconds)
        self.field_seconds = max(0.0, field_seconds)
        self.field_deadline: float | None = None

    def start_field(self) -> float:
        self.field_deadline = min(self.track_deadline, self.clock() + self.field_seconds)
        return self.remaining_seconds()

    def remaining_seconds(self) -> float:
        deadline = self.track_deadline
        if self.field_deadline is not None:
            deadline = min(deadline, self.field_deadline)
        return max(0.0, deadline - self.clock())

    def can_start_request(self) -> bool:
        return self.remaining_seconds() > 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Exported recording JSON array")
    parser.add_argument("--previous-state", help="Prior queue JSON, including search attempts")
    parser.add_argument("--out", default="artifacts/missing-metadata-queue.json")
    parser.add_argument("--field-timeout", type=float, default=DEFAULT_FIELD_BUDGET_SECONDS)
    parser.add_argument("--track-timeout", type=float, default=DEFAULT_TRACK_BUDGET_SECONDS)
    args = parser.parse_args()
    records = json.loads(Path(args.input).read_text(encoding="utf-8"))
    previous = json.loads(Path(args.previous_state).read_text(encoding="utf-8")) if args.previous_state else None
    report = build_gap_queue(records, previous, args.field_timeout, args.track_timeout)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["totals"], ensure_ascii=False))


if __name__ == "__main__":
    main()
