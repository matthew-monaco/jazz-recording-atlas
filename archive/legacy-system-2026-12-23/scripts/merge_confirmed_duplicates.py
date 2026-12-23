#!/usr/bin/env python3
"""Apply only corroborated ISRC duplicate merges and preserve release history."""
from __future__ import annotations
import argparse
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

try:
    from audit_duplicate_candidates import candidate_pairs, release_date
    from ingest_musicbrainz import stable_id
except ModuleNotFoundError:
    from scripts.audit_duplicate_candidates import candidate_pairs, release_date
    from scripts.ingest_musicbrainz import stable_id


def clearly_earlier(candidate: str, current: str) -> bool:
    a, b = candidate.split("-"), current.split("-")
    try:
        if int(a[0]) != int(b[0]): return int(a[0]) < int(b[0])
        if len(a) < 2 or len(b) < 2: return False
        if int(a[1]) != int(b[1]): return int(a[1]) < int(b[1])
        if len(a) < 3 or len(b) < 3: return False
        return int(a[2]) < int(b[2])
    except (ValueError, IndexError):
        return False


def choose_survivor(members: list[dict]) -> str | None:
    dated = [(release_date(m), m["id"]) for m in members if release_date(m)]
    if not dated: return None
    earliest_date, survivor = dated[0]
    for candidate_date, candidate_id in dated[1:]:
        if candidate_date == earliest_date:
            survivor = min(survivor, candidate_id)
        elif clearly_earlier(candidate_date, earliest_date):
            earliest_date, survivor = candidate_date, candidate_id
        elif not clearly_earlier(earliest_date, candidate_date):
            return None  # incomparable date precision; do not guess
    return survivor


def merge_recording(db: sqlite3.Connection, survivor_id: str, merged_id: str) -> None:
    db.row_factory = sqlite3.Row
    survivor = db.execute("SELECT * FROM recording WHERE id=?", (survivor_id,)).fetchone()
    merged = db.execute("SELECT * FROM recording WHERE id=?", (merged_id,)).fetchone()
    if not survivor or not merged: return
    db.execute(
        """UPDATE recording SET duration_ms=COALESCE(duration_ms,?),
           recording_date=COALESCE(recording_date,?),
           recording_date_precision=CASE WHEN recording_date IS NULL THEN ? ELSE recording_date_precision END,
           recording_date_confidence=CASE WHEN recording_date IS NULL THEN ? ELSE recording_date_confidence END,
           group_id=COALESCE(group_id,?),label=COALESCE(label,?),
           merge_cluster_id=COALESCE(merge_cluster_id,?) WHERE id=?""",
        (merged["duration_ms"], merged["recording_date"], merged["recording_date_precision"],
         merged["recording_date_confidence"], merged["group_id"], merged["label"],
         stable_id("merge-cluster", survivor_id), survivor_id),
    )
    db.execute("UPDATE release_track SET recording_id=? WHERE recording_id=?", (survivor_id, merged_id))
    # Preserve track-level session/personnel evidence when duplicate recording rows collapse.
    db.execute("UPDATE recording_session_track SET recording_id=? WHERE recording_id=?", (survivor_id, merged_id))

    for row in db.execute("SELECT * FROM recording_artist_credit WHERE recording_id=?", (merged_id,)).fetchall():
        exists = db.execute(
            "SELECT 1 FROM recording_artist_credit WHERE recording_id=? AND artist_mbid=? AND display_order=?",
            (survivor_id, row["artist_mbid"], row["display_order"]),
        ).fetchone()
        if not exists:
            db.execute(
                """INSERT INTO recording_artist_credit
                   (id,recording_id,artist_mbid,credited_name,artist_type,person_id,group_id,source_status,display_order)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (stable_id("merged-artist-credit", f"{survivor_id}:{row['artist_mbid']}:{row['display_order']}"),
                 survivor_id,row["artist_mbid"],row["credited_name"],row["artist_type"],
                 row["person_id"],row["group_id"],row["source_status"],row["display_order"]),
            )
    db.execute("DELETE FROM recording_artist_credit WHERE recording_id=?", (merged_id,))

    for row in db.execute("SELECT * FROM recording_credit WHERE recording_id=?", (merged_id,)).fetchall():
        existing = db.execute(
            """SELECT id FROM recording_credit WHERE recording_id=? AND person_id=?
               AND credit_type=? AND credited_as IS ?""",
            (survivor_id,row["person_id"],row["credit_type"],row["credited_as"]),
        ).fetchone()
        if existing:
            target_id = existing["id"]
        else:
            target_id = stable_id("merged-recording-credit",
                f"{survivor_id}:{row['person_id']}:{row['credit_type']}:{row['credited_as'] or ''}")
            db.execute(
                """INSERT INTO recording_credit
                   (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (target_id,survivor_id,row["person_id"],row["credit_type"],row["credited_as"],
                 row["role_note"],row["source_status"],row["display_order"]),
            )
        for inst in db.execute("SELECT instrument_id FROM recording_credit_instrument WHERE credit_id=?",
                               (row["id"],)).fetchall():
            db.execute("INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
                       (target_id,inst["instrument_id"]))
    db.execute("DELETE FROM recording_credit WHERE recording_id=?", (merged_id,))

    db.execute("""INSERT OR IGNORE INTO recording_work(recording_id,work_id,work_order,relationship)
                  SELECT ?,work_id,work_order,relationship FROM recording_work WHERE recording_id=?""",
               (survivor_id,merged_id))
    db.execute("DELETE FROM recording_work WHERE recording_id=?", (merged_id,))
    db.execute("""INSERT OR IGNORE INTO recording_genre(recording_id,genre_id)
                  SELECT ?,genre_id FROM recording_genre WHERE recording_id=?""",
               (survivor_id,merged_id))
    db.execute("DELETE FROM recording_genre WHERE recording_id=?", (merged_id,))

    for row in db.execute("SELECT * FROM external_identifier WHERE entity_type='recording' AND entity_id=?",
                          (merged_id,)).fetchall():
        conflict = db.execute(
            "SELECT id FROM external_identifier WHERE namespace=? AND external_id=? AND entity_id<>?",
            (row["namespace"],row["external_id"],merged_id),
        ).fetchone()
        if conflict: db.execute("DELETE FROM external_identifier WHERE id=?", (row["id"],))
        else: db.execute("UPDATE external_identifier SET entity_id=? WHERE id=?", (survivor_id,row["id"]))

    db.execute(
        """INSERT OR IGNORE INTO recording_identifier_observation
           (id,recording_id,namespace,external_id,source_id,source_url)
           SELECT id || ':merged',?,namespace,external_id,source_id,source_url
           FROM recording_identifier_observation WHERE recording_id=?""",
        (survivor_id,merged_id),
    )
    db.execute("DELETE FROM recording_identifier_observation WHERE recording_id=?", (merged_id,))
    db.execute("UPDATE source_assertion SET entity_id=? WHERE entity_type='recording' AND entity_id=?",
               (survivor_id,merged_id))

    old_spotify = db.execute("SELECT 1 FROM spotify_match WHERE recording_id=?", (merged_id,)).fetchone()
    new_spotify = db.execute("SELECT 1 FROM spotify_match WHERE recording_id=?", (survivor_id,)).fetchone()
    if old_spotify and not new_spotify:
        db.execute("UPDATE spotify_match SET recording_id=? WHERE recording_id=?", (survivor_id,merged_id))
    elif old_spotify:
        db.execute("DELETE FROM spotify_match WHERE recording_id=?", (merged_id,))

    rationale = ("Shared ISRC, exact normalized title, shared artist credit, duration within two seconds, "
                 "and no conflicting take/session markers; survivor selected by earliest comparable release.")
    db.execute(
        """INSERT OR IGNORE INTO merge_decision
           (id,entity_type,survivor_id,merged_id,decision,rationale) VALUES(?,?,?,?,'merged',?)""",
        (stable_id("merge-decision",f"recording:{survivor_id}:{merged_id}"),
         "recording",survivor_id,merged_id,rationale),
    )
    db.execute("DELETE FROM recording WHERE id=?", (merged_id,))


def merge_eligible_cliques(db: sqlite3.Connection, records: list[dict]) -> list[tuple[str,str]]:
    by_id = {r["id"]:r for r in records if r.get("id")}
    edges = {frozenset(p["recordingIds"]) for p in candidate_pairs(records)
             if p.get("mergeEligible") and p.get("classification")=="high_confidence_duplicate"}
    neighbors: dict[str,set[str]] = defaultdict(set)
    for edge in edges:
        a,b = tuple(edge); neighbors[a].add(b); neighbors[b].add(a)
    visited: set[str] = set(); merges=[]
    for start in sorted(neighbors):
        if start in visited: continue
        component=set(); stack=[start]
        while stack:
            node=stack.pop()
            if node in component: continue
            component.add(node); stack.extend(neighbors[node]-component)
        visited |= component
        if len(component)<2: continue
        if any(frozenset((a,b)) not in edges for a in component for b in component if a<b):
            continue
        survivor=choose_survivor([by_id[x] for x in component if x in by_id])
        if survivor:
            merges.extend((survivor,x) for x in sorted(component-{survivor}))
    return merges


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",default="data/atlas.sqlite3")
    parser.add_argument("--input",default="src/recordings.json")
    args=parser.parse_args()
    records=json.loads(Path(args.input).read_text(encoding="utf-8"))
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        merges=merge_eligible_cliques(db,records)
        for survivor,merged in merges: merge_recording(db,survivor,merged)
        print(f"Applied {len(merges)} high-confidence recording merges.")
        for survivor,merged in merges: print(f"MERGED {merged} -> {survivor}")


if __name__=="__main__": main()
