#!/usr/bin/env python3
"""Generate conservative recording-duplicate candidates; never merges automatically."""
from __future__ import annotations
import argparse, json, re, unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

def key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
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

def date_sort(value: str | None):
    if not value: return (1, "9999-99-99")
    return (0, value.ljust(10, "0"))

def candidate_pairs(records: list[dict], duration_tolerance: int = 3) -> list[dict]:
    """Pair by same normalized title + shared credited artist + close duration,
    or by an exact shared recording identifier (MusicBrainz recording ID/ISRC).
    A missing duration never qualifies on its own. """
    valid = [r for r in records if r.get("id") and r.get("title")]
    by_title = defaultdict(list)
    for r in valid:
        k = key(r["title"])
        if k: by_title[k].append(r)
    pairs = {}
    for title, group in by_title.items():
        for i, left in enumerate(group):
            for right in group[i+1:]:
                la, ra = artists(left), artists(right)
                ld, rd = left.get("durationSeconds"), right.get("durationSeconds")
                if la & ra and isinstance(ld, (int,float)) and isinstance(rd, (int,float)) and abs(ld-rd) <= duration_tolerance:
                    ids = sorted([left["id"], right["id"]])
                    pairs[tuple(ids)] = {"recordingIds": ids, "normalizedTitle": title,
                        "sharedArtists": sorted(la & ra), "durationDifferenceSeconds": abs(ld-rd),
                        "evidence": ["normalized_title", "shared_artist_credit", "close_duration"]}
    # Exact recording identifiers are strong linkage evidence even if title spelling differs.
    indexed = defaultdict(list)
    for r in valid:
        for ns, vals in identifiers(r).items():
            if ns in {"musicbrainz-recording", "isrc"}:
                for val in vals: indexed[(ns,val)].append(r)
    for (ns,val), group in indexed.items():
        for i,left in enumerate(group):
            for right in group[i+1:]:
                ids=tuple(sorted([left["id"],right["id"]]))
                item=pairs.setdefault(ids, {"recordingIds":list(ids),"normalizedTitle":key(left["title"]),
                    "sharedArtists":sorted(artists(left)&artists(right)),"durationDifferenceSeconds":None,"evidence":[]})
                item["evidence"].append("shared_"+ns+"_identifier")
    return sorted(pairs.values(), key=lambda x:(x["normalizedTitle"],x["recordingIds"]))

def build_report(records: list[dict]) -> dict:
    lookup={r["id"]:r for r in records if r.get("id")}
    pairs=candidate_pairs(records)
    # Group connected candidates for review, but canonical suggestion is always
    # the earliest dated member; ties/missing dates remain deterministic and explicit.
    adjacency=defaultdict(set)
    for p in pairs:
        a,b=p["recordingIds"]; adjacency[a].add(b); adjacency[b].add(a)
    seen=set(); clusters=[]
    for start in sorted(adjacency):
        if start in seen: continue
        stack=[start]; ids=[]; seen.add(start)
        while stack:
            current=stack.pop(); ids.append(current)
            for nxt in sorted(adjacency[current]):
                if nxt not in seen: seen.add(nxt); stack.append(nxt)
        if len(ids)<2: continue
        members=sorted((lookup[x] for x in ids), key=lambda r:(date_sort(release_date(r)),r["id"]))
        earliest=release_date(members[0])
        clusters.append({
            "suggestedCanonicalId":members[0]["id"] if earliest else None,
            "canonicalSelectionStatus":"earliest_known_release" if earliest else "needs_release_date_research",
            "earliestKnownReleaseDate":earliest,
            "members":[{"id":r["id"],"title":r["title"],"durationSeconds":r.get("durationSeconds"),
                "earliestReleaseDate":release_date(r),"artistCredits":[a.get("name") for a in r.get("artistCredits",[])]}
                for r in members],
            "candidatePairs":[p for p in pairs if set(p["recordingIds"]).issubset(set(ids))]
        })
    clusters.sort(key=lambda c:(c["earliestKnownReleaseDate"] or "9999",c["members"][0]["title"].casefold()))
    return {"candidatePairCount":len(pairs),"candidateClusterCount":len(clusters),
            "candidateRecordingCount":len({m["id"] for c in clusters for m in c["members"]}),
            "automaticMergesPerformed":0,
            "policy":"No automatic merges. Confirm same performance first; among confirmed duplicates, canonical recording is the earliest known release. Re-evaluate canonical choice when an earlier release is discovered. Preserve later release appearances and never merge distinct takes, edits, or live performances.",
            "clusters":clusters}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",default="src/recordings.json")
    p.add_argument("--output",default="duplicate-candidates.json")
    a=p.parse_args()
    records=json.loads(Path(a.input).read_text(encoding="utf-8"))
    report=build_report(records)
    Path(a.output).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"Found {report['candidatePairCount']} candidate pairs in {report['candidateClusterCount']} clusters; no merges performed.")

if __name__=="__main__": main()
