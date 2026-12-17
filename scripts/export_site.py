#!/usr/bin/env python3
"""Export reviewed recordings to the frontend JSON contract."""
from __future__ import annotations
import argparse, json, sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--out", default=str(ROOT / "src" / "recordings.json"))
    parser.add_argument("--include-candidates", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect(args.db); db.row_factory = sqlite3.Row
    statuses = ("verified", "needs_review", "candidate") if args.include_candidates else ("verified",)
    marks = ",".join("?" for _ in statuses); output = []
    for row in db.execute("SELECT r.*,g.name AS group_name FROM recording r LEFT JOIN musical_group g ON g.id=r.group_id WHERE r.review_status IN ("+marks+") ORDER BY r.canonical_title COLLATE NOCASE", statuses):
        credits = []
        sql = """SELECT rc.*,p.canonical_name,p.birth_date,p.death_date,GROUP_CONCAT(i.name,'|') instruments
                 FROM recording_credit rc JOIN person p ON p.id=rc.person_id
                 LEFT JOIN recording_credit_instrument rci ON rci.credit_id=rc.id
                 LEFT JOIN instrument i ON i.id=rci.instrument_id
                 WHERE rc.recording_id=? GROUP BY rc.id ORDER BY rc.display_order"""
        for c in db.execute(sql, (row["id"],)):
            life = ""
            if c["birth_date"] or c["death_date"]:
                life = "("+(c["birth_date"] or "????")[:4]+"–"+(c["death_date"] or "")[:4]+")"
            credits.append({"personId":c["person_id"],"name":c["canonical_name"],"lifeDates":life,
                "instruments":c["instruments"].split("|") if c["instruments"] else [],
                "creditType":c["credit_type"],"sourceStatus":c["source_status"]})
        # Composition credits belong to the underlying work, not a release.
        # Carry linked composer/lyricist evidence onto each recording view.
        work_sql = """SELECT DISTINCT wc.person_id,wc.role,wc.source_status,
                      p.canonical_name,p.birth_date,p.death_date
                      FROM recording_work rw
                      JOIN work_credit wc ON wc.work_id=rw.work_id
                      JOIN person p ON p.id=wc.person_id
                      WHERE rw.recording_id=? ORDER BY wc.role,p.canonical_name"""
        for wc in db.execute(work_sql, (row["id"],)):
            life = ""
            if wc["birth_date"] or wc["death_date"]:
                life = "("+(wc["birth_date"] or "????")[:4]+"–"+(wc["death_date"] or "")[:4]+")"
            role = "lyricist" if wc["role"] == "lyricist" else (
                "composer" if wc["role"] == "composer" else "arranger")
            credits.append({"personId":wc["person_id"],"name":wc["canonical_name"],
                "lifeDates":life,"instruments":[],"creditType":role,
                "sourceStatus":wc["source_status"]})
        spotify = db.execute("SELECT * FROM spotify_match WHERE recording_id=?", (row["id"],)).fetchone()
        genres = [g[0] for g in db.execute("SELECT genre.name FROM recording_genre JOIN genre ON genre.id=recording_genre.genre_id WHERE recording_genre.recording_id=? ORDER BY genre.name", (row["id"],))]
        provenance = [src[0] for src in db.execute("SELECT DISTINCT source.name FROM source_assertion JOIN source ON source.id=source_assertion.source_id WHERE source_assertion.entity_type=? AND source_assertion.entity_id=? ORDER BY source.name", ("recording", row["id"]))]
        output.append({"id":row["id"],"title":row["canonical_title"],
            "durationSeconds":round(row["duration_ms"]/1000) if row["duration_ms"] else None,
            "recordingDate":{"value":row["recording_date"],"precision":row["recording_date_precision"],"confidence":row["recording_date_confidence"]},
            "earliestReleaseDate":{"value":row["earliest_release_date"],"precision":row["earliest_release_precision"],"confidence":"unknown"},
            "groupName":row["group_name"],"label":row["label"],"credits":credits,"genres":genres,"provenance":provenance,
            "reviewStatus":row["review_status"],"spotify":{"status":spotify["match_status"] if spotify else "pending",
            "trackId":spotify["spotify_track_id"] if spotify else None,"url":spotify["spotify_url"] if spotify else None}})
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Exported", len(output), "recordings to", out)
if __name__ == "__main__": main()
