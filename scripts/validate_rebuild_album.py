#!/usr/bin/env python3
"""Strict pre-publication checks for a single album research report."""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

ID_RE=re.compile(r"^[A-Za-z0-9]{22}$")
REQUIRED=("title","artist","primary_release_title","earliest_release_year","composer","duration_ms","personnel")

def validate(report):
    errors=[]
    tracks=report.get("tracks",[])
    if not tracks: errors.append("Album has no tracks.")
    bonus=(report.get("release_history") or {}).get("bonus_track_candidates",[])
    candidate_ids={x.get("recording_mbid") for x in bonus}
    enriched_ids={t.get("recording_mbid") for t in tracks if t.get("is_bonus")}
    unresolved=candidate_ids-enriched_ids
    if unresolved:
        errors.append(f"{len(unresolved)} later-edition track(s) were discovered but have not yet been enriched and validated.")
    duplicates=(report.get("release_history") or {}).get("duplicate_candidates",[])
    if duplicates:
        errors.append(f"{len(duplicates)} possible duplicate recording(s) need identity reconciliation before publication.")
    seen=[]
    require_recording_date=bool((report.get("album") or {}).get("require_recording_date"))
    for i,t in enumerate(tracks,1):
        for field in REQUIRED:
            value=t.get(field)
            variant=str(t.get("variant") or "").casefold()
            explicitly_uncredited=(field=="personnel" and t.get("is_bonus")
                and t.get("personnel_status")=="not_separately_credited"
                and (variant in {"alternate take","undubbed version","breakdown","false start"}
                     or variant.startswith(("take ","vocal overdub"))))
            explicitly_not_composed=(field=="composer" and variant=="spoken introduction"
                and t.get("composer_status")=="not_a_composition" and bool(t.get("composer_note")))
            if not value and not explicitly_uncredited and not explicitly_not_composed:
                errors.append(f"Track {i} ({t.get('title')}): missing {field}.")
        if require_recording_date and (not t.get("recording_date") or t.get("recording_date")=="not found yet"):
            errors.append(f"Track {i} ({t.get('title')}): missing recording_date.")
        if t.get("duration_ms") is not None and int(t["duration_ms"])<=0:
            errors.append(f"Track {i} ({t.get('title')}): duration must be positive.")
        if t.get("recording_date") and t.get("recording_date")!="not found yet" and t.get("earliest_release_year"):
            year=re.search(r"\d{4}",str(t["recording_date"]))
            if year and int(year.group())>int(t["earliest_release_year"]):
                errors.append(f"Track {i} ({t.get('title')}): recording date is later than its earliest release year.")
        if t.get("is_bonus") and (not t.get("from_release_label") or not t.get("first_appearance_year")):
            errors.append(f"Track {i} ({t.get('title')}): later-edition track needs its first-appearance label.")
        if t.get("spotify_track_id") and ID_RE.fullmatch(str(t["spotify_track_id"])):
            seen.append(t["spotify_track_id"])
        lyricists=t.get("lyricist") or []
        lyricist_status=str(t.get("lyricist_status") or "").casefold()
        no_lyricist_status={"instrumental","no_lyrics","no_lyricist","not_applicable","confirmed_none"}
        if not lyricists and lyricist_status not in no_lyricist_status:
            errors.append(f"Track {i} ({t.get('title')}): lyricist status is unknown; confirm lyricist or document instrumental/no-lyrics status.")
        for role,people in (("composer",t.get("composer") or []),("lyricist",lyricists),("personnel",t.get("personnel") or [])):
            if isinstance(people,dict): people=[people]
            for person in people:
                if not isinstance(person,dict):
                    errors.append(f"Track {i} ({t.get('title')}): {role} entry must identify a person.")
                    continue
                name=str(person.get("name") or "").strip()
                if not name:
                    errors.append(f"Track {i} ({t.get('title')}): {role} entry is missing a name.")
                if name.casefold() not in {"traditional","anonymous"} and not (person.get("life_dates") or (person.get("birth_year") and (person.get("death_year") or person.get("is_living")))):
                    errors.append(f"Track {i} ({t.get('title')}): missing life dates for {role} {name}.")
                if role=="personnel" and not (person.get("instruments") or person.get("instrument")):
                    errors.append(f"Track {i} ({t.get('title')}): personnel needs an instrument for {name}.")
    if len(seen)!=len(set(seen)):
        errors.append("Spotify track IDs are not unique within this album.")
    expected=(report.get("album") or {}).get("expected_original_tracks")
    original_count=report.get("original_track_count",sum(1 for t in tracks if not t.get("is_bonus")))
    if expected and original_count!=expected:
        errors.append(f"Expected {expected} original tracks; found {original_count}.")
    expected_total=(report.get("album") or {}).get("expected_total_tracks")
    if expected_total and len(tracks)!=expected_total:
        errors.append(f"Expected {expected_total} total tracks including later-edition additions; found {len(tracks)}.")
    return errors

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("report")
    args=ap.parse_args()
    report=json.loads(Path(args.report).read_text(encoding="utf-8"))
    errors=validate(report)
    print(json.dumps({"album":(report.get("album") or {}).get("title"),"track_count":len(report.get("tracks",[])),"publishable":not errors,"errors":errors},indent=2))
    return 1 if errors else 0

if __name__=="__main__": sys.exit(main())
