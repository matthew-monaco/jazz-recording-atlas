#!/usr/bin/env python3
"""Import a normalized CSV as unreviewed recording candidates with source provenance."""
from __future__ import annotations
import argparse, csv, sqlite3, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
FIELDS = {"title", "duration_ms", "recording_date", "recording_date_precision"}
def main() -> None:
    parser=argparse.ArgumentParser()
    parser.add_argument("csv_file")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--db", default=str(ROOT/"data"/"atlas.sqlite3"))
    args=parser.parse_args()
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        if not db.execute("SELECT 1 FROM source WHERE id=?", (args.source_id,)).fetchone():
            raise SystemExit("Unknown source id. Register the source in the source table before importing.")
        count=0
        with open(args.csv_file, newline="", encoding="utf-8-sig") as handle:
            reader=csv.DictReader(handle)
            missing=FIELDS-set(reader.fieldnames or [])
            if missing: raise SystemExit("CSV is missing required columns: "+", ".join(sorted(missing)))
            for n,row in enumerate(reader, start=1):
                title=(row.get("title") or "").strip()
                if not title: continue
                rid=(row.get("id") or "").strip() or str(uuid.uuid5(uuid.NAMESPACE_URL, f"{args.source_id}:{n}:{title}"))
                precision=(row.get("recording_date_precision") or "unknown").strip().lower()
                if precision not in {"year","month","day","unknown"}: precision="unknown"
                duration=(row.get("duration_ms") or "").strip()
                db.execute("""INSERT OR IGNORE INTO recording(id,canonical_title,duration_ms,recording_date,recording_date_precision,review_status)
                              VALUES(?,?,?,?,?,'candidate')""",(rid,title,int(duration) if duration.isdigit() else None,(row.get("recording_date") or "").strip() or None,precision))
                for field in ("title","duration_ms","recording_date"):
                    value=(row.get(field) or "").strip()
                    if value:
                        db.execute("""INSERT INTO source_assertion(id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,confidence,assertion_status)
                                      VALUES(?,?,?,?,?,?,?,?,?)""",(str(uuid.uuid4()),"recording",rid,field,value,args.source_id,(row.get("source_url") or "").strip() or None,"medium","candidate"))
                count+=1
        db.commit()
    print(f"Imported {count} candidate rows. Nothing was marked verified.")
if __name__=="__main__": main()
