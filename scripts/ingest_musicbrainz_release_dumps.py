#!/usr/bin/env python3
"""Stream MusicBrainz release JSONL into album-first bundles with canonical crosswalks."""
from __future__ import annotations
import argparse, csv, gzip, json, shutil, sqlite3, subprocess
from pathlib import Path
from typing import Any, Iterable

def open_json_text(path: Path):
    if path.suffix == ".xz":
        if not shutil.which("xz"): raise RuntimeError("xz executable required for .xz input")
        proc=subprocess.Popen(["xz","-dc",str(path)],stdout=subprocess.PIPE,text=True,encoding="utf-8")
        assert proc.stdout is not None
        return proc.stdout,proc
    if path.suffix == ".zst":
        if not shutil.which("zstd"): raise RuntimeError("zstd executable required for .zst input")
        proc=subprocess.Popen(["zstd","-dc",str(path)],stdout=subprocess.PIPE,text=True,encoding="utf-8")
        assert proc.stdout is not None
        return proc.stdout,proc
    if path.suffix == ".gz": return gzip.open(path,"rt",encoding="utf-8"),None
    return path.open(encoding="utf-8"),None

def jsonl(path: Path) -> Iterable[dict[str, Any]]:
    stream,proc=open_json_text(path)
    try:
        for n,line in enumerate(stream,1):
            if line.strip():
                try: value=json.loads(line)
                except json.JSONDecodeError as e: raise ValueError(f"{path}:{n}: {e}") from e
                if not isinstance(value,dict): raise ValueError(f"{path}:{n}: expected object")
                yield value
    finally:
        stream.close()
        if proc:
            code=proc.wait()
            if code: raise RuntimeError(f"decompression failed for {path}: {code}")

def csv_rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)

def canonical_maps(release_path: Path, recording_path: Path):
    releases, recordings = {}, {}
    for r in csv_rows(release_path):
        if r.get("release_mbid") and r.get("canonical_release_mbid") and r.get("release_group_mbid"):
            releases[r["release_mbid"]] = {"canonical_release_mbid": r["canonical_release_mbid"],
                                           "release_group_mbid": r["release_group_mbid"]}
    for r in csv_rows(recording_path):
        if r.get("recording_mbid") and r.get("canonical_recording_mbid"):
            recordings[r["recording_mbid"]] = {"canonical_recording_mbid": r["canonical_recording_mbid"],
                                                "canonical_release_mbid": r.get("canonical_release_mbid") or ""}
    return releases, recordings

def credit(items):
    if not isinstance(items, list): return ""
    return "".join(str(x.get("name") or (x.get("artist") or {}).get("name") or "") +
                   str(x.get("joinphrase") or "") for x in items if isinstance(x, dict)).strip()

def normalize_release(raw, release_maps=None, recording_maps=None, canonical_db=None):
    rid = str(raw.get("id") or "")
    rg = raw.get("release-group") or {}
    media = []
    for i, medium in enumerate(raw.get("media") or [], 1):
        tracks = []
        for t in medium.get("tracks") or []:
            rec = t.get("recording") or {}
            recid = str(rec.get("id") or "")
            cmap = recording_maps.get(recid, {}) if recording_maps is not None else {}
            if canonical_db is not None and recid:
                row = canonical_db.execute("SELECT canonical_recording_mbid, canonical_release_mbid FROM canonical_recording_redirect WHERE recording_mbid=?", (recid,)).fetchone()
                if row: cmap = {"canonical_recording_mbid": row[0], "canonical_release_mbid": row[1]}
            tracks.append({
                "track_mbid": t.get("id"), "position": t.get("position"), "number": t.get("number"),
                "title": t.get("title") or rec.get("title") or "", "track_artist_credit": credit(t.get("artist-credit")), "recording_mbid": recid or None,
                "recording_length_ms": rec.get("length"), "recording_artist_credit": credit(rec.get("artist-credit")),
                "canonical_recording_mbid_candidate": cmap.get("canonical_recording_mbid"),
                "canonical_release_mbid_candidate": cmap.get("canonical_release_mbid"),
                "recording_relationships": rec.get("relations") or []
            })
        media.append({"position": medium.get("position", i), "format": medium.get("format"),
                      "title": medium.get("title"), "track_count_reported": medium.get("track-count"), "tracks": tracks})
    rmap = release_maps.get(rid, {}) if release_maps is not None else {}
    if canonical_db is not None and rid:
        row = canonical_db.execute("SELECT canonical_release_mbid, release_group_mbid FROM canonical_release_redirect WHERE release_mbid=?", (rid,)).fetchone()
        if row: rmap = {"canonical_release_mbid": row[0], "release_group_mbid": row[1]}
    reported = [m.get("track_count_reported") for m in media]
    expected = sum(int(x) for x in reported) if reported and all(str(x or "").isdigit() for x in reported) else None
    return {
        "review_unit": "album", "release_mbid": rid, "release_group_mbid": rg.get("id") or rmap.get("release_group_mbid"), "release_group_title": rg.get("title"),
        "release_group_primary_type": rg.get("primary-type"), "release_group_secondary_types": rg.get("secondary-types") or [],
        "title": raw.get("title") or "", "release_artist_credit": credit(raw.get("artist-credit")),
        "edition_date": raw.get("date"), "country": raw.get("country"), "status": raw.get("status"),
        "barcode": raw.get("barcode"), "labels": [
            {"label": (x.get("label") or {}).get("name"), "label_mbid": (x.get("label") or {}).get("id"),
             "catalog_number": x.get("catalog-number")} for x in raw.get("label-info") or []],
        "canonical_release_mbid_candidate": rmap.get("canonical_release_mbid"),
        "canonical_release_map_status": "mapped" if rmap else "not_mapped",
        "media": media, "observed_track_count": sum(len(m["tracks"]) for m in media),
        "expected_track_count": expected, "tracklist_status": "candidate",
        "source": {"dataset": "musicbrainz-json-release-dump", "entity_mbid": rid,
                   "url": f"https://musicbrainz.org/release/{rid}" if rid else None},
        "canonicalization_policy": "suggestion_only_no_automatic_merges"
    }

def ingest(release_jsonl, canonical_release_csv, canonical_recording_csv, output, postgres_release_csv=None, canonical_index=None):
    db = sqlite3.connect(canonical_index) if canonical_index else None
    rm, cm = (None, None) if db else canonical_maps(canonical_release_csv, canonical_recording_csv)
    pg = {}
    if postgres_release_csv:
        for row in csv_rows(postgres_release_csv):
            if row.get("release_mbid"): pg[row["release_mbid"]] = row
    output.parent.mkdir(parents=True, exist_ok=True)
    total = mapped = crosschecked = 0
    with output.open("w", encoding="utf-8") as out:
        for raw in jsonl(release_jsonl):
            item = normalize_release(raw, rm, cm, db)
            pgrow = pg.get(item["release_mbid"])
            item["postgresql_crosscheck"] = ({"status":"matched", "row":pgrow} if pgrow else
                                               {"status":"not_present_in_export"} if postgres_release_csv else
                                               {"status":"not_supplied"})
            total += 1; mapped += item["canonical_release_map_status"] == "mapped"
            crosschecked += bool(pgrow)
            out.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    canonical_recording_count = db.execute("SELECT COUNT(*) FROM canonical_recording_redirect").fetchone()[0] if db else len(cm)
    if db: db.close()
    return {"release_entities_processed": total, "canonical_release_mappings": mapped,
            "canonical_recording_mappings_loaded": canonical_recording_count, "postgresql_release_crosschecks": crosschecked,
            "output": str(output), "policy":"album_first_preserve_original_mbids_no_auto_merge_no_publishability_claim"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--release-jsonl",type=Path,required=True)
    p.add_argument("--canonical-release-csv",type=Path)
    p.add_argument("--canonical-recording-csv",type=Path)
    p.add_argument("--canonical-index",type=Path,help="Disk-backed SQLite index from build_musicbrainz_canonical_index.py")
    p.add_argument("--postgres-release-csv",type=Path)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not a.canonical_index and (not a.canonical_release_csv or not a.canonical_recording_csv):
        p.error("provide --canonical-index or both canonical CSV mapping files")
    print(json.dumps(ingest(a.release_jsonl,a.canonical_release_csv,a.canonical_recording_csv,a.output,a.postgres_release_csv,a.canonical_index),indent=2))
if __name__=="__main__": main()
