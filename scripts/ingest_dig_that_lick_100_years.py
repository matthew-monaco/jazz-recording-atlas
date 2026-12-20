#!/usr/bin/env python3
"""Import Dig That Lick's structured 1960s-2010s track/session/personnel data."""
from __future__ import annotations
import argparse, json, re, sqlite3, uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
import requests

ROOT = Path(__file__).resolve().parents[1]
REPO = "ppquadrat/DigThatLick"
REVISION = "982eaf61bf262a3e30f39b5ab161e87e8d8518a6"
DATA_DIR = "DATA/DTL1000_1960-2020_json_v0"
DATA_FILES = ["1960s.csv_110_musinstr.json","1970s.csv_110_musinstr.json","1980s.csv_110_musinstr.json","1990s.csv_110_musinstr.json","2000s.csv_110_musinstr.json","2010s.csv_110_musinstr.json"]
REPO_URL = f"https://github.com/{REPO}"
PAPER_URL = "https://www.eecs.qmul.ac.uk/~simond/pub/2022/ProutskovaEtAl-JWS2022-JazzOntology.pdf"
SOURCE_ID = "dig-that-lick-illinois-performances"
NAMESPACE = uuid.UUID("f89d0c7a-2a7c-4d50-a6d0-3a3e67bbf48b")

INSTRUMENTS = {
 "p":("Piano","keyboard"),"b":("Bass","strings"),"d":("Drums","percussion"),
 "as":("Alto saxophone","wind"),"ts":("Tenor saxophone","wind"),"tp":("Trumpet","brass"),
 "tb":("Trombone","brass"),"g":("Guitar","strings"),"cl":("Clarinet","wind"),
 "fl":("Flute","wind"),"vcl":("Vocals","vocal"),"vib":("Vibraphone","percussion"),
 "vln":("Violin","strings"),"org":("Organ","keyboard"),"sop":("Soprano saxophone","wind"),
 "bar":("Baritone saxophone","wind"),"bs":("Baritone saxophone","wind"),
 "flhrn":("Flugelhorn","brass"),"fhr":("Flugelhorn","brass"),"b-cl":("Bass clarinet","wind"),
 "cga":("Congas","percussion"),"el-g":("Electric guitar","strings"),"el-b":("Electric bass","strings"),
 "el-p":("Electric piano","keyboard"),"cello":("Cello","strings"),"viola":("Viola","strings"),
 "perc":("Percussion","percussion"),"b-tb":("Bass trombone","brass"),"bgo":("Bongos","percussion"),
 "wbd":("Washboard","percussion"),"tu":("Tuba","brass"),"mar":("Marimba","percussion"),
 "accor":("Accordion","keyboard"),"hca":("Harmonica","wind"),"hrn":("French horn","brass"),
 "bassoon":("Bassoon","wind"),"oboe":("Oboe","wind"),"harp":("Harp","strings"),
 "mand":("Mandolin","strings"),"oud":("Oud","strings"),"sitar":("Sitar","strings"),
 "tabla":("Tabla","percussion"),"timb":("Timpani","percussion"),"coro":("Choir","vocal"),
 "voice":("Voice","vocal"),"rap":("Rap vocals","vocal"),"sax":("Saxophone","wind"),
 "saxes":("Saxophones","wind"),"reeds":("Reeds","wind"),"keyboards":("Keyboards","keyboard"),
 "electronics":("Electronics","electronic"),"synt":("Synthesizer","electronic"),
 "sampler":("Sampler","electronic"),"turntables":("Turntables","electronic"),
 "cnt":("Cornet","brass"),"cor":("Cornet","brass"),"pic":("Piccolo","wind"),
 "pic-fl":("Piccolo flute","wind"),"alto-fl":("Alto flute","wind"),"b-fl":("Bass flute","wind"),
 "bassax":("Bass saxophone","wind"),"dobro":("Dobro","strings"),"dulcimer":("Dulcimer","strings"),
 "euph":("Euphonium","brass"),"tub":("Tuba","brass"),"marimba":("Marimba","percussion"),
 "cajon":("Cajon","percussion"),"bata":("Bata drums","percussion"),"djembe":("Djembe","percussion"),
 "bells":("Bells","percussion"),"cowbell":("Cowbell","percussion"),"shaker":("Shaker","percussion")
}
ROLE_CODES={"arr":"arranger","cond":"conductor","dir":"conductor","ldr":"leader","comp":"composer",
            "concertmaster":"leader","contractor":"other","orchester mgr":"other","principal":"other",
            "prog":"other","programming":"other","sampling":"other"}

def stable_id(kind: str, value: Any) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{value}"))

def raw_file_url(filename: str) -> str:
    return f"https://raw.githubusercontent.com/{REPO}/{REVISION}/{DATA_DIR}/{filename}"

def fetch_tracks(session: requests.Session | None = None) -> list[dict[str, Any]]:
    client=session or requests.Session()
    tracks=[]
    for filename in DATA_FILES:
        response=client.get(raw_file_url(filename),timeout=(20,120)); response.raise_for_status()
        for group in response.json():
            if isinstance(group,dict):
                for value in group.values():
                    if isinstance(value,dict) and value.get("track_id") is not None:
                        item=dict(value); item["_source_file"]=filename; tracks.append(item)
    return tracks

def deduplicate_tracks(tracks):
    grouped=defaultdict(list)
    for item in tracks: grouped[str(item.get("track_id"))].append(item)
    result=[]
    for track_id,items in grouped.items():
        def quality(x):
            try: cost=int(x.get("match_cost",9))
            except (TypeError,ValueError): cost=9
            completeness=sum(bool(x.get(k)) for k in ("title","trackname","time_location","session_full_id","release_id","tune_id","musician_instrument","segmentid"))
            return cost,-completeness,x.get("_source_file","")
        ranked=sorted(items,key=quality)
        best=dict(ranked[0])
        # Keep the best-quality row as the authority for conflicts, but fill
        # blanks from duplicate copies so complementary source evidence survives.
        for candidate in ranked[1:]:
            for field,value in candidate.items():
                if field.startswith("_") or field=="track_id" or value in (None,"",[],{}):
                    continue
                if best.get(field) in (None,"",[],{}):
                    best[field]=value
        roster=[]
        seen_roster=set()
        for candidate in ranked:
            for credit in candidate.get("musician_instrument") or []:
                key=(str(credit.get("musician_id","")),str(credit.get("instrument_id","")),
                     str(credit.get("musician_name","")).strip(),str(credit.get("instrument_name","")).strip())
                if key not in seen_roster:
                    seen_roster.add(key); roster.append(credit)
        if roster:
            best["musician_instrument"]=roster
        best["_source_files"]=sorted({str(x.get("_source_file","")) for x in items})
        result.append(best)
    result.sort(key=lambda x:int(x.get("track_id",0)))
    return result,len(tracks)-len(result)

def parse_segment_duration(segmentid):
    m=re.search(r"_(\d+)\.(\d{2})\.(\d{2})\.(\d{6})-(\d+)\.(\d{2})\.(\d{2})\.(\d{6})",str(segmentid or ""))
    if not m: return None,None
    v=[int(x) for x in m.groups()]
    start=(((v[0]*60+v[1])*60+v[2])*1_000_000)+v[3]
    end=(((v[4]*60+v[5])*60+v[6])*1_000_000)+v[7]
    if end<=start: return None,None
    return round(start/1000),round((end-start)/1000)

def parse_time_location(value):
    raw=str(value or "").strip()
    if not raw: return None,"unknown",None,None
    patterns=[
      (r"([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})$","%B %d, %Y","day"),
      (r"([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})$","%b %d, %Y","day"),
      (r"([A-Za-z]+),?\s+(\d{4})$","%B %Y","month"),
      (r"([A-Za-z]+),?\s+(\d{4})$","%b %Y","month"),
      (r"(\d{4})$","%Y","year")]
    if re.search(r"\b\d{4}\s*(?:&|and|/|[-–])\s*\d{2,4}$",raw,re.I):
        return None,"unknown",raw,None
    for pattern,fmt,precision in patterns:
        m=re.search(pattern,raw,re.I)
        if not m: continue
        date_text=(f"{m.group(1)} {m.group(2)}, {m.group(3)}" if precision=="day" else f"{m.group(1)} {m.group(2)}" if precision=="month" else m.group(1))
        try: parsed=datetime.strptime(date_text,fmt)
        except ValueError: continue
        normalized=parsed.strftime("%Y-%m-%d") if precision=="day" else parsed.strftime("%Y-%m") if precision=="month" else parsed.strftime("%Y")
        location=raw[:m.start()].strip(" ,;")
        vm=re.search(r'["“]([^"”]+)["”]',location)
        return normalized,precision,location or None,vm.group(1).strip() if vm else None
    return None,"unknown",raw,None

def parse_track_number(filename):
    m=re.search(r"/(\d+)\s+[^/]+$",str(filename or ""))
    return int(m.group(1)) if m else None

def match_confidence(cost):
    try: v=int(cost)
    except (TypeError,ValueError): return "unknown"
    return {0:"high",1:"medium",2:"low"}.get(v,"unknown")

def register_source(db):
    db.execute("""INSERT OR IGNORE INTO source
      (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
      VALUES(?,?,?,?,?,?,?,?)""",
      (SOURCE_ID,"Dig That Lick - structured 1960s-2010s performance metadata","database",
       REPO_URL,"Unspecified in source repository",REPO_URL,
       "Dig That Lick / The Jazz Ontology; Proutskova et al., Web Semantics 74 (2022), 100735.",
       "Pinned DTL1000 JSON files. Track, session, release, tune, musician and instrument IDs are source-scoped. Match cost 0/1/2 is retained. No cross-source identity merges are performed."))

def add_assertion(db,entity_type,entity_id,field,value,source_url,locator,confidence="medium",notes=""):
    if value is None or value=="": return
    asserted=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,sort_keys=True)
    db.execute("""INSERT OR IGNORE INTO source_assertion
      (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,source_locator,confidence,assertion_status,notes)
      VALUES(?,?,?,?,?,?,?,?,?,'candidate',?)""",
      (stable_id(f"assertion:{field}",f"{entity_id}:{locator}:{asserted}"),entity_type,entity_id,
       field,asserted,SOURCE_ID,source_url,locator,confidence,notes or None))

def label_and_catalog(labelid):
    raw=str(labelid or "").strip()
    if not raw: return None,None
    if "_" not in raw: return raw.replace("_"," "),None
    label,catalog=raw.rsplit("_",1)
    return label.replace("_"," ").strip() or None,catalog.strip() or None

def import_tracks(db,raw_tracks):
    register_source(db)
    tracks,duplicate_rows=deduplicate_tracks(raw_tracks)
    releases=defaultdict(list); sessions=defaultdict(list); works=defaultdict(list)
    people=defaultdict(set); person_sources={}; instrument_codes={}; instrument_sources={}
    for t in tracks:
        if t.get("release_id") is not None: releases[str(t["release_id"])].append(t)
        sk=str(t.get("session_full_id") or t.get("session_id") or f"track-{t['track_id']}")
        sessions[sk].append(t)
        if t.get("tune_id") is not None: works[str(t["tune_id"])].append(t)
        for m in t.get("musician_instrument") or []:
            mid=str(m.get("musician_id") or "0"); name=str(m.get("musician_name") or "").strip()
            if mid!="0" and name:
                people[mid].add(name); person_sources.setdefault(mid,t.get("_source_file") or DATA_FILES[0])
            code=str(m.get("instrument_name") or "").strip()
            if code:
                instrument_codes[code]=int(m.get("instrument_id") or 0)
                instrument_sources.setdefault(code,t.get("_source_file") or DATA_FILES[0])

    for key,items in releases.items():
        first=items[0]; label,catalog=label_and_catalog(first.get("labelid"))
        album=next((str(x.get("album") or "").strip() for x in items if str(x.get("album") or "").strip()),"")
        title=album or f"{label or 'Unknown label'} {catalog or key} (album title unavailable)"
        rid=stable_id("dtl-release",key)
        db.execute("INSERT OR IGNORE INTO release(id,title,label,catalog_number,notes) VALUES(?,?,?,?,?)",
          (rid,title,label,catalog,f"Dig That Lick source release ID {key}; title fallback only because source album field is blank."))
        db.execute("""INSERT OR IGNORE INTO release_identifier(id,release_id,identifier_type,value,description,source_id)
          VALUES(?,?,?,?,?,?)""",
          (stable_id("dtl-release-xid",key),rid,"dig-that-lick-release",key,"Dig That Lick internal release identifier",SOURCE_ID))
        url=raw_file_url(first.get("_source_file") or DATA_FILES[0])
        add_assertion(db,"release",rid,"album_title",album or None,url,f"release_id={key}","high" if album else "low")
        add_assertion(db,"release",rid,"label_catalog_identifier",first.get("labelid"),url,f"release_id={key}")

    for key,items in works.items():
        first=items[0]; title=str(first.get("title") or first.get("trackname") or "").strip()
        if not title: continue
        wid=stable_id("dtl-work",key)
        db.execute("INSERT OR IGNORE INTO musical_work(id,canonical_title,work_type,notes) VALUES(?,?,'composition',?)",
          (wid,title,f"Dig That Lick tune ID {key}; source identity not reconciled to other work records."))
        db.execute("""INSERT OR IGNORE INTO external_identifier(id,entity_type,entity_id,namespace,external_id,source_id)
          VALUES(?,?,?,?,?,?)""",
          (stable_id("dtl-work-xid",key),"work",wid,"dig-that-lick-tune",key,SOURCE_ID))
        url=raw_file_url(first.get("_source_file") or DATA_FILES[0])
        add_assertion(db,"work",wid,"source_tune_title",title,url,f"tune_id={key}")
        add_assertion(db,"work",wid,"source_tune_id",key,url,f"tune_id={key}")

    person_ids={}
    for mid,names in people.items():
        ordered=sorted(names,key=lambda x:(len(x),x.casefold())); canonical=ordered[0]
        pid=stable_id("dtl-person",mid); person_ids[mid]=pid
        db.execute("INSERT OR IGNORE INTO person(id,canonical_name,sort_name) VALUES(?,?,?)",(pid,canonical,canonical))
        db.execute("""INSERT OR IGNORE INTO external_identifier(id,entity_type,entity_id,namespace,external_id,source_id)
          VALUES(?,?,?,?,?,?)""",
          (stable_id("dtl-person-xid",mid),"person",pid,"dig-that-lick-musician",mid,SOURCE_ID))
        for alias in sorted(names-{canonical}):
            db.execute("INSERT OR IGNORE INTO person_alias(person_id,alias,source_id) VALUES(?,?,?)",(pid,alias,SOURCE_ID))
        person_url=raw_file_url(person_sources[mid])
        add_assertion(db,"person",pid,"source_musician_id",mid,person_url,f"musician_id={mid}")
        add_assertion(db,"person",pid,"source_name",canonical,person_url,f"musician_id={mid}")

    instrument_ids={}
    for code,source_instrument_id in instrument_codes.items():
        mapping=INSTRUMENTS.get(code.casefold())
        if not mapping: continue
        name,family=mapping; iid=stable_id("dtl-instrument",name.casefold()); instrument_ids[code]=iid
        db.execute("INSERT OR IGNORE INTO instrument(id,name,family) VALUES(?,?,?)",(iid,name,family))
        add_assertion(db,"instrument",iid,"source_instrument_code",code,raw_file_url(instrument_sources[code]),f"instrument_id={source_instrument_id}")

    session_ids={}
    for key,items in sessions.items():
        first=items[0]; sid=stable_id("dtl-session",key); session_ids[key]=sid
        sdate,precision,location,venue=parse_time_location(first.get("time_location"))
        source_url=raw_file_url(first.get("_source_file") or DATA_FILES[0])
        costs=[match_confidence(x.get("match_cost")) for x in items]
        session_confidence="unknown" if not sdate else "low" if "low" in costs else "medium" if "medium" in costs else "high"
        metadata={"session_full_id":first.get("session_full_id"),"session_id":first.get("session_id"),
          "time_location":first.get("time_location"),"track_ids":[x.get("track_id") for x in items],
          "match_costs":[x.get("match_cost") for x in items],
          "release_ids":sorted({str(x.get("release_id")) for x in items if x.get("release_id") is not None})}
        db.execute("""INSERT OR IGNORE INTO recording_session
          (id,source_id,source_url,source_locator,session_date,session_date_precision,location,venue,
           notes_raw,report_metadata,confidence,review_status)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,'candidate')""",
          (sid,SOURCE_ID,source_url,f"session_full_id={key}",sdate,precision,location,venue,
           str(first.get("time_location") or ""),json.dumps(metadata,ensure_ascii=False,sort_keys=True),
           session_confidence))
        add_assertion(db,"session",sid,"time_location",first.get("time_location"),source_url,f"session_full_id={key}",session_confidence)
        if sdate: add_assertion(db,"session",sid,"session_date",sdate,source_url,f"session_full_id={key}",session_confidence,f"precision={precision}")
        add_assertion(db,"session",sid,"session_full_id",key,source_url,f"session_full_id={key}")

    recordings=release_tracks=session_tracks=credits=work_links=0
    for t in tracks:
        tid=str(t.get("track_id")); title=str(t.get("title") or t.get("trackname") or "").strip()
        if not title: continue
        rid=stable_id("dtl-recording",tid)
        sk=str(t.get("session_full_id") or t.get("session_id") or f"track-{tid}")
        sid=session_ids[sk]
        rdate,precision,location,venue=parse_time_location(t.get("time_location"))
        cost=t.get("match_cost"); confidence=match_confidence(cost)
        start_ms,duration_ms=parse_segment_duration(t.get("segmentid"))
        full_segment=start_ms==0 and duration_ms is not None
        recording_duration=duration_ms if full_segment and confidence=="high" else None
        source_file=t.get("_source_file") or DATA_FILES[0]; source_url=raw_file_url(source_file)
        locator=f"track_id={tid};file={source_file}"
        db.execute("""INSERT OR IGNORE INTO recording
          (id,canonical_title,duration_ms,recording_date,recording_date_precision,recording_date_confidence,review_status,notes)
          VALUES(?,?,?,?,?,?,'candidate',?)""",
          (rid,title,recording_duration,rdate,precision,confidence if rdate else "unknown",
           f"Dig That Lick track ID {tid}; match_cost={cost}; segment duration is source evidence, not necessarily commercial-release duration."))
        db.execute("""INSERT OR IGNORE INTO external_identifier(id,entity_type,entity_id,namespace,external_id,source_id)
          VALUES(?,?,?,?,?,?)""",
          (stable_id("dtl-recording-xid",tid),"recording",rid,"dig-that-lick-track",tid,SOURCE_ID))
        recordings+=1
        roster=t.get("musician_instrument") or []
        notes={"source":"Dig That Lick DTL1000/Illinois metadata","track_id":tid,"audioid":t.get("audioid"),
          "segmentid":t.get("segmentid"),"match_cost":cost,"source_files":t.get("_source_files",[]),"musician_instrument":roster,
          "tune_id":t.get("tune_id"),"release_id":t.get("release_id"),"labelid":t.get("labelid"),
          "album":t.get("album"),"time_location":t.get("time_location")}
        db.execute("""INSERT OR IGNORE INTO recording_session_track
          (id,session_id,recording_id,source_track_title,track_position,source_locator,
           source_duration_ms,performance_notes,match_status,match_rationale)
          VALUES(?,?,?,?,?,?,?,?, 'candidate',?)""",
          (stable_id("dtl-session-track",tid),sid,rid,title,tid,locator,duration_ms,
           json.dumps(notes,ensure_ascii=False,sort_keys=True),
           f"Source row defines a DTL track candidate; match_cost={cost}; no cross-source identity merge."))
        session_tracks+=1

        release_key=str(t.get("release_id") or "")
        if release_key:
            release_id=stable_id("dtl-release",release_key); track_number=parse_track_number(t.get("filename"))
            if track_number is not None:
                db.execute("""INSERT OR IGNORE INTO release_track
                  (id,release_id,recording_id,disc_number,track_number,position,track_title,duration_ms)
                  VALUES(?,?,?,1,?,?,?,?)""",
                  (stable_id("dtl-release-track",f"{release_key}:{tid}"),release_id,rid,
                   track_number,str(track_number),title,duration_ms if full_segment and confidence=="high" else None))
                release_tracks+=1
            add_assertion(db,"recording",rid,"source_release_id",release_key,source_url,locator,confidence)
            add_assertion(db,"recording",rid,"source_album_title",t.get("album"),source_url,locator,confidence)
            add_assertion(db,"recording",rid,"source_label_catalog",t.get("labelid"),source_url,locator,confidence)

        if t.get("tune_id") is not None:
            tune_key=str(t["tune_id"]); wid=stable_id("dtl-work",tune_key)
            if db.execute("SELECT 1 FROM musical_work WHERE id=?",(wid,)).fetchone():
                db.execute("INSERT OR IGNORE INTO recording_work(recording_id,work_id,work_order,relationship) VALUES(?,?,1,'performance')",(rid,wid))
                work_links+=1
            add_assertion(db,"recording",rid,"source_tune_id",tune_key,source_url,locator,confidence)
        add_assertion(db,"recording",rid,"performer_roster",roster,source_url,locator,confidence,
          "Per-track musician/instrument roster; all imported credits remain candidate.")

        grouped={}
        for order,m in enumerate(roster,1):
            mid=str(m.get("musician_id") or "0"); name=str(m.get("musician_name") or "").strip()
            code=str(m.get("instrument_name") or "").strip()
            if mid=="0" or not name or mid not in person_ids: continue
            credit_type=ROLE_CODES.get(code.casefold(),"performer")
            entry=grouped.setdefault((mid,credit_type),{"person_id":person_ids[mid],"name":name,"codes":set(),"instruments":set(),"order":order})
            if code: entry["codes"].add(code)
            if code in instrument_ids and credit_type=="performer": entry["instruments"].add(instrument_ids[code])
        for (mid,credit_type),entry in grouped.items():
            credit_id=stable_id("dtl-credit",f"{tid}:{mid}:{credit_type}")
            codes=sorted(entry["codes"])
            db.execute("""INSERT OR IGNORE INTO recording_credit
              (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
              VALUES(?,?,?,?,?,?,'candidate',?)""",
              (credit_id,rid,entry["person_id"],credit_type,entry["name"],
               f"Dig That Lick musician_id={mid}; source codes={','.join(codes)}",entry["order"]))
            for iid in entry["instruments"]:
                db.execute("INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",(credit_id,iid))
            credits+=1

        add_assertion(db,"recording",rid,"title",title,source_url,locator,confidence)
        if rdate: add_assertion(db,"recording",rid,"recording_date",rdate,source_url,locator,confidence,f"precision={precision}")
        add_assertion(db,"recording",rid,"time_location",t.get("time_location"),source_url,locator,confidence)
        add_assertion(db,"recording",rid,"match_cost",cost,source_url,locator,confidence,
          "DTL source matching cost retained as quality evidence, not a cross-source identity score.")
        add_assertion(db,"recording",rid,"audio_segment_duration_ms",duration_ms,source_url,locator,confidence,
          "Audio-segment duration; only full segments with match_cost 0 populate recording duration.")

    return {"source_rows":len(raw_tracks),"unique_tracks":len(tracks),"duplicate_rows":duplicate_rows,
      "recordings":recordings,"sessions":len(sessions),"releases":len(releases),"works":len(works),
      "people":len(people),"known_instruments":len(instrument_ids),"release_tracks":release_tracks,
      "session_tracks":session_tracks,"recording_credits":credits,"recording_work_links":work_links}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",default=str(ROOT/"data"/"atlas.sqlite3"))
    parser.add_argument("--offline-dir",help="Optional directory containing the six pinned JSON files.")
    args=parser.parse_args()
    if args.offline_dir:
        tracks=[]
        for filename in DATA_FILES:
            data=json.loads((Path(args.offline_dir)/filename).read_text(encoding="utf-8"))
            for group in data:
                if isinstance(group,dict):
                    for value in group.values():
                        if isinstance(value,dict) and value.get("track_id") is not None:
                            item=dict(value); item["_source_file"]=filename; tracks.append(item)
    else:
        session=requests.Session()
        session.headers.update({"User-Agent":"JazzRecordingAtlas/0.1 (+https://github.com/matthew-monaco/jazz-recording-atlas)"})
        tracks=fetch_tracks(session)
    db_path=Path(args.db); db_path.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT/"data"/"schema.sql").read_text(encoding="utf-8"))
        result=import_tracks(db,tracks); db.commit()
    print(json.dumps({"source":SOURCE_ID,"revision":REVISION,**result},sort_keys=True))

if __name__=="__main__": main()
