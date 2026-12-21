#!/usr/bin/env python3
"""Hierarchical Wikipedia section enrichment for the four-album jazz pilot."""
from __future__ import annotations
import argparse, json, re, sqlite3, time, unicodedata, sys
from pathlib import Path
from urllib.parse import unquote
import mwparserfromhell
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest_musicbrainz import stable_id, SOURCE_ID

API = "https://en.wikipedia.org/w/api.php"
MB = "https://musicbrainz.org/ws/2"

def norm(value):
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()

def clean(value):
    return re.sub(r"\s+", " ", mwparserfromhell.parse(str(value)).strip_code()).strip()

def fetch_page(session, title):
    response = session.get(API, params={
        "action":"query", "titles":title, "redirects":"1",
        "prop":"info|revisions", "inprop":"url",
        "rvprop":"ids|timestamp|content", "rvslots":"main",
        "format":"json", "formatversion":"2"
    }, timeout=60)
    response.raise_for_status()
    payload=response.json()
    pages=payload.get("query",{}).get("pages",[])
    if not pages or pages[0].get("missing"): raise RuntimeError(f"Wikipedia page missing: {title}")
    page=pages[0]; revisions=page.get("revisions") or []
    if not revisions: raise RuntimeError(f"Wikipedia returned no revision: {title}")
    rev=revisions[0]; slot=(rev.get("slots") or {}).get("main") or {}
    return page, rev, slot.get("content") or slot.get("*") or ""

def parse_recorded_period(recorded):
    """Return only the precision justified by the full album recording-period text."""
    from datetime import datetime
    text = str(recorded or "")
    year_match = re.search(r"\b(18|19|20)\d{2}\b", text)
    date_tokens = re.findall(r"\b[A-Z][a-z]+\s+\d{1,2}\b", text)
    has_day_range = bool(re.search(r"\b\d{1,2}\s*[–-]\s*\d{1,2}\b", text))
    full_dates = re.findall(r"[A-Z][a-z]+ \d{1,2}, \d{4}", text)
    if len(date_tokens) == 1 and len(full_dates) == 1 and not has_day_range:
        try:
            return datetime.strptime(full_dates[0], "%B %d, %Y").date().isoformat(), "day"
        except ValueError:
            pass
    if year_match:
        return year_match.group(0), "year"
    return None, "unknown"


def personnel_lines(wikitext):
    code=mwparserfromhell.parse(wikitext)
    sections=code.get_sections(include_lead=False, include_headings=True)
    rows=[]; locators=[]
    for section in sections:
        headings=section.filter_headings()
        if not headings: continue
        heading=clean(headings[0].title).casefold()
        if ("personnel" not in heading and norm("Art Blakey and the Jazz Messengers") not in norm(heading)
            and norm("Miles Davis") not in norm(heading)
            and norm("John Coltrane") not in norm(heading)
            and norm("The Dave Brubeck Quartet") not in norm(heading)):
            continue
        if "technical" in heading: continue
        locators.append(clean(headings[0].title))
        for line in str(section).splitlines():
            stripped=line.strip()
            if not stripped.startswith(("*", "#", ";", ":")): continue
            value=clean(stripped.lstrip("*#;: "))
            value=re.sub(r"\[\d+\]", "", value).strip()
            if not value or len(value)>240: continue
            match=re.match(r"^(.{2,90}?)\s*[–—-]\s*(.{2,100})$", value)
            if not match: continue
            name,instrument=match.group(1).strip(" *"),match.group(2).strip()
            if not name or not instrument: continue
            instrument_terms = (
                "trumpet","cornet","flugelhorn","saxophone","trombone","tuba","clarinet",
                "flute","piccolo","piano","organ","keyboard","guitar","bass","drum",
                "percussion","vibraphone","marimba","violin","viola","cello","harp",
                "harmonica","banjo","mandolin","accordion","vocal","voice","strings",
            )
            if not any(term in instrument.casefold() for term in instrument_terms): continue
            if any(x in instrument.casefold() for x in ("producer","engineer","photography","liner notes","mastering","reissue","design","artwork","supervision","coordination","records","compact disc","vinyl record")): continue
            scope_match=re.search(r"\s+(except on|on)\s+(.+)$",instrument,re.I)
            applicability=(scope_match.group(1)+" "+scope_match.group(2)).strip() if scope_match else None
            clean_instrument=instrument[:scope_match.start()].strip() if scope_match else instrument
            rows.append({"name":name,"instrument":clean_instrument,"applicability":applicability,"raw":value})
    unique={}
    for row in rows: unique[(norm(row["name"]),norm(row["instrument"]))]=row
    return list(unique.values()), locators

def mb_person(db, session, name, pause):
    existing=db.execute("SELECT id,musicbrainz_id FROM person WHERE lower(canonical_name)=lower(?)",(name,)).fetchone()
    if existing: return existing[0], existing[1]
    time.sleep(pause)
    try:
        response=session.get(MB+"/artist/",params={"query":f'artist:"{name}"',"limit":10,"fmt":"json"},timeout=45)
        response.raise_for_status()
        matches=[a for a in response.json().get("artists",[]) if norm(a.get("name"))==norm(name)]
    except requests.RequestException as exc:
        print(f"MusicBrainz person lookup deferred for {name}: {exc}")
        return None, None
    ids={a.get("id") for a in matches if a.get("id")}
    if len(ids)!=1: return None, None
    artist=next(a for a in matches if a.get("id") in ids)
    mbid=artist["id"]; pid=stable_id("person",mbid)
    db.execute("INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",(pid,artist.get("name") or name,mbid))
    db.execute("""INSERT OR IGNORE INTO external_identifier
        (id,entity_type,entity_id,namespace,external_id,source_id)
        VALUES(?,?,?,?,?,?)""",(stable_id("person-xid",mbid),"person",pid,"musicbrainz-artist",mbid,SOURCE_ID))
    return pid,mbid

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--manifest",default="data/pilot-albums.json")
    p.add_argument("--db",default="data/pilot.sqlite3")
    p.add_argument("--report",default="artifacts/pilot-hierarchical-research.json")
    p.add_argument("--pause",type=float,default=1.1)
    args=p.parse_args()
    manifest=json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    wiki=requests.Session(); wiki.headers["User-Agent"]="JazzRecordingAtlas/0.2 (https://github.com/matthew-monaco/jazz-recording-atlas)"
    mb=requests.Session(); mb.headers["User-Agent"]="JazzRecordingAtlas/0.2 (https://github.com/matthew-monaco/jazz-recording-atlas)"
    report={"albums":[],"summary":{"pagesProcessed":0,"personnelEntries":0,"linkedReleaseTracks":0,"unlinkedTracks":0,"errors":[]}}
    with sqlite3.connect(args.db) as db:
        db.row_factory=sqlite3.Row
        db.executescript((ROOT/"data/schema.sql").read_text(encoding="utf-8"))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('wikipedia','Wikipedia album articles','publication','https://en.wikipedia.org/','CC BY-SA 4.0',
            'https://creativecommons.org/licenses/by-sa/4.0/','Wikipedia contributors; article revision retained.',
            'Section-level personnel and recording metadata; album/session scope is preserved.')""")
        for album in manifest["albums"]:
            item={"album":album["album"],"page":album["source_page"],"personnel":[],"linkedTracks":0,"unlinkedTracks":[],"status":"ok"}
            try:
                title=unquote(album["source_page"].split("/wiki/")[-1]).replace("_"," ")
                page,rev,wikitext=fetch_page(wiki,title)
                roster,locators=personnel_lines(wikitext)
                item.update({"pageTitle":page.get("title"),"pageId":page.get("pageid"),"revisionId":rev.get("revid"),
                             "revisionTimestamp":rev.get("timestamp"),"personnelSectionLocators":locators,
                             "personnel":roster})
                report["summary"]["pagesProcessed"]+=1
                report["summary"]["personnelEntries"]+=len(roster)
                if album.get("original_release"):
                    original=album["original_release"]
                    release_id=stable_id("pilot-original-release",
                        f"{album['album']}:{original['release_year']}:{original.get('catalog_number') or ''}")
                    exists=db.execute("SELECT id FROM release WHERE id=?",(release_id,)).fetchone()
                    if not exists: release_id=None
                else:
                    pinned_mbid=album.get("musicbrainz_release_id")
                    if pinned_mbid:
                        candidates=db.execute("SELECT id FROM release WHERE musicbrainz_release_id=?",(pinned_mbid,)).fetchall()
                        release_id=candidates[0]["id"] if len(candidates)==1 else None
                    else:
                        rows=db.execute("SELECT id,title,release_date FROM release").fetchall()
                        candidates=[r for r in rows if norm(r["title"])==norm(album["album"]) and
                                    (not r["release_date"] or str(r["release_date"])[:4]==str(album["release_year"]))]
                        release_id=candidates[0]["id"] if len(candidates)==1 else None
                recorded=None; studio=None; label=None; producer=None
                for template in mwparserfromhell.parse(wikitext).filter_templates(recursive=True):
                    if norm(str(template.name)) in ("infobox album","infobox musical album"):
                        for param in template.params:
                            key=norm(str(param.name))
                            if key=="recorded": recorded=clean(param.value)
                            elif key in ("studio","studios"): studio=clean(param.value)
                            elif key in ("label","labels"): label=clean(param.value)
                            elif key=="producer": producer=clean(param.value)
                session_id=stable_id("wikipedia-session",f"{page['pageid']}:{rev['revid']}")
                session_date,date_precision=parse_recorded_period(recorded)
                location=("Hackensack, New Jersey" if album["album"]=="Moanin'" else
                          "New York City" if studio and "New York" in studio else None)
                db.execute("""INSERT OR IGNORE INTO recording_session
                    (id,source_id,source_url,source_locator,leader,session_date,session_date_precision,
                     location,venue,label,personnel_raw,notes_raw,report_metadata,confidence,review_status)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'medium','candidate')""",
                    (session_id,"wikipedia",page.get("canonicalurl") or album["source_page"],
                     "Personnel section; album/session scope",album["artist"],session_date,date_precision,
                     location,studio,label,json.dumps(roster,ensure_ascii=False),
                     json.dumps([{"recordedText":recorded,"studio":studio,"producer":producer}],ensure_ascii=False),
                     json.dumps({"pageId":page["pageid"],"revisionId":rev["revid"]},ensure_ascii=False)))
                for order,entry in enumerate(roster,1):
                    try:
                        pid,_=mb_person(db,mb,entry["name"],args.pause)
                    except requests.RequestException as exc:
                        pid=None
                        item.setdefault("personResolutionErrors",[]).append(
                            {"name":entry["name"],"error":f"{type(exc).__name__}: {exc}"})
                    db.execute("""INSERT OR IGNORE INTO recording_session_personnel
                        (id,session_id,person_id,person_name,instrument,applicability_text,source_status,display_order)
                        VALUES(?,?,?,?,?,?,'candidate',?)""",
                        (stable_id("session-personnel",f"{session_id}:{norm(entry['name'])}:{norm(entry['instrument'])}"),
                         session_id,pid,entry["name"],entry["instrument"],entry.get("applicability"),order))
                if release_id:
                    tracks=db.execute("SELECT id,recording_id,track_title,disc_number,track_number FROM release_track WHERE release_id=?",(release_id,)).fetchall()
                    expected_norm={norm(x) for x in album["tracks"]}
                    for track in tracks:
                        if norm(track["track_title"]) not in expected_norm: continue
                        if not track["recording_id"]: continue
                        db.execute("""INSERT OR IGNORE INTO recording_session_track
                            (id,session_id,recording_id,source_track_title,track_position,source_locator,
                             match_status,match_rationale)
                            VALUES(?,?,?,?,?,?,'candidate',?)""",
                            (stable_id("wiki-session-track",f"{session_id}:{track['id']}"),session_id,
                             track["recording_id"],track["track_title"],f"{track['disc_number']}.{track['track_number']}",
                             "Original album release tracklist",
                             "Exact MusicBrainz release-track relationship; personnel remains session-scoped, not asserted as track-specific."))
                        item["linkedTracks"]+=1
                        if session_date:
                            db.execute("""UPDATE recording SET
                                recording_date=COALESCE(recording_date,?),
                                recording_date_precision=CASE WHEN recording_date IS NULL THEN ? ELSE recording_date_precision END,
                                recording_date_confidence=CASE WHEN recording_date IS NULL THEN 'medium' ELSE recording_date_confidence END
                                WHERE id=?""",(session_date,date_precision,track["recording_id"]))
                    linked_norm={norm(t["track_title"]) for t in tracks if t["recording_id"]}
                    item["unlinkedTracks"]=[x for x in album["tracks"] if norm(x) not in linked_norm]
                else:
                    item["unlinkedTracks"]=album["tracks"][:]
                if release_id and roster:
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,'wikipedia',?,?, 'medium','candidate',?)""",
                        (stable_id("wiki-personnel-roster",f"{page['pageid']}:{rev['revid']}"),
                         "release",release_id,"personnel_roster",json.dumps(roster,ensure_ascii=False),
                         page.get("canonicalurl") or album["source_page"],"Personnel section",
                         json.dumps({"pageId":page["pageid"],"revisionId":rev["revid"]},ensure_ascii=False)))
                if release_id:
                    if label:
                        db.execute("UPDATE release SET label=COALESCE(label,?) WHERE id=?", (label,release_id))
                    for field_name,value in (("recorded_period",recorded),("studio",studio),
                                              ("producer",producer),("label",label)):
                        if not value: continue
                        db.execute("""INSERT OR IGNORE INTO source_assertion
                            (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                             source_locator,confidence,assertion_status,notes)
                            VALUES(?,?,?,?,?,'wikipedia',?,?, 'medium','candidate',?)""",
                            (stable_id("wiki-album-field",f"{page['pageid']}:{rev['revid']}:{field_name}"),
                             "release",release_id,field_name,value,
                             page.get("canonicalurl") or album["source_page"],
                             "Album infobox",json.dumps({"pageId":page["pageid"],"revisionId":rev["revid"]},ensure_ascii=False)))
                report["summary"]["linkedReleaseTracks"]+=item["linkedTracks"]
                report["summary"]["unlinkedTracks"]+=len(item["unlinkedTracks"])
                db.commit()
            except Exception as exc:
                item["status"]="error"; item["error"]=f"{type(exc).__name__}: {exc}"
                report["summary"]["errors"].append({"album":album["album"],"error":item["error"]})
            report["albums"].append(item)
            print(f"{item['status'].upper()} {album['album']}: {len(item.get('personnel',[]))} personnel; {item['linkedTracks']} release-track links")
    out=Path(args.report); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))

if __name__=="__main__": main()
