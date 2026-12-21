#!/usr/bin/env python3
"""Hierarchical Wikipedia section enrichment for the four-album jazz pilot."""
from __future__ import annotations
import argparse, json, re, sqlite3, time, unicodedata, sys, html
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
    if revisions:
        rev=revisions[0]; slot=(rev.get("slots") or {}).get("main") or {}
        wikitext=slot.get("content") or slot.get("*") or ""
    else:
        parsed=session.get(API,params={"action":"parse","page":page.get("title",title),
            "prop":"wikitext|revid","format":"json"},timeout=60)
        parsed.raise_for_status()
        parse_data=parsed.json().get("parse") or {}
        raw=parse_data.get("wikitext") or ""
        wikitext=raw.get("*","") if isinstance(raw,dict) else raw
        if not wikitext: raise RuntimeError(f"Wikipedia query and parse endpoints returned no wikitext: {title}")
        rev={"revid":parse_data.get("revid"),"timestamp":None}
    return page, rev, wikitext

def parse_recorded_period(recorded):
    """Return only the precision justified by the full album recording-period text."""
    from datetime import datetime
    text = str(recorded or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}",text):
        return text,"day"
    if re.fullmatch(r"\d{4}-\d{2}",text):
        return text,"month"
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


def fetch_jazzdisco_confirmation(session, url, album):
    response=session.get(url,timeout=45)
    response.raise_for_status()
    raw=html.unescape(re.sub(r"<[^>]+>"," ",response.text))
    flat=norm(raw)
    required=["van gelder studio","hackensack nj","october 30 1958","blue note blp 4003"]
    missing=[term for term in required if norm(term) not in flat]
    aliases=album.get("track_title_aliases",{})
    for canonical in album["tracks"]:
        if not any(norm(candidate) in flat for candidate in [canonical]+aliases.get(canonical,[])):
            missing.append(canonical)
    if missing:
        raise RuntimeError("Jazzdisco corroboration missing: "+", ".join(missing))
    return {"source_id":"jazzdisco","url":url,
            "locator":"Van Gelder Studio, Hackensack, NJ, October 30, 1958; Blue Note BLP 4003 original track list"}



def track_title_present(title, text):
    title_norm=norm(title)
    text_norm=norm(text)
    if title_norm and title_norm in text_norm:
        return True
    compact_title=re.sub(r"[^a-z0-9]","",title_norm)
    compact_text=re.sub(r"[^a-z0-9]","",text_norm)
    return bool(compact_title and compact_title in compact_text)


def fetch_jazzdisco_track_map(session,url,album,groups):
    """Verify track-to-session date mappings against the specialist Jazzdisco page."""
    response=session.get(url,timeout=45)
    response.raise_for_status()
    raw=response.text
    raw=re.sub(r"(?is)<(script|style).*?>.*?</\1>"," ",raw)
    raw=re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|td|th|li|h1|h2|h3|h4|dt|dd)>","\n",raw)
    text=html.unescape(re.sub(r"<[^>]+>"," ",raw))
    flat=norm(text)
    album_marker=norm("Time Out Columbia CL 1397")
    album_start=flat.find(album_marker)
    if album_start<0:
        raise RuntimeError("Jazzdisco page did not confirm the Time Out / Columbia CL 1397 album entry.")
    from datetime import date
    positions={}
    for group in groups:
        parsed=date.fromisoformat(group["date"])
        needle=norm(f"{parsed.strftime('%B')} {parsed.day}, {parsed.year}")
        position=flat.find(needle,album_start)
        if position<0:
            raise RuntimeError(f"Jazzdisco Time Out entry did not contain session date {group['date']}.")
        positions[group["date"]]=position
    ordered=sorted(positions.items(),key=lambda item:item[1])
    for index,(session_date,start) in enumerate(ordered):
        end=ordered[index+1][1] if index+1<len(ordered) else min(len(flat),start+1800)
        block=flat[start:end]
        group=next(g for g in groups if g["date"]==session_date)
        missing=[title for title in group["tracks"] if not track_title_present(title,block)]
        if missing:
            raise RuntimeError(f"Jazzdisco session {session_date} did not contain mapped tracks: {missing}")
    return {"source_id":"jazzdisco","url":url,
            "locator":"Paul Desmond catalog; Time Out, Columbia CL 1397; dated NYC session blocks",
            "match_status":"verified","confidence":"high"}


def fetch_rvg_session(session, url, album):
    response=session.get(url,timeout=45)
    response.raise_for_status()
    raw=response.text
    raw=re.sub(r"(?is)<(script|style).*?>.*?</\1>"," ",raw)
    raw=re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|td|th|li|h1|h2|h3|dt|dd)>","\n",raw)
    text=html.unescape(re.sub(r"<[^>]+>"," ",raw))
    flat=re.sub(r"\s+"," ",text)
    def field(label,next_label):
        match=re.search(re.escape(label)+r"\s*\|?\s*(.*?)\s*"+re.escape(next_label),flat,re.I)
        return match.group(1).strip() if match else None
    date_text=field("Date:","Label/Number:")
    label_number=field("Label/Number:","Personnel:")
    personnel_text=field("Personnel:","Tracks:")
    tracks_text=field("Tracks:","Location:")
    location=field("Location:","Producer:")
    if location and norm(location)=="hackensack":
        location="Hackensack, New Jersey"
    producer=field("Producer:","Liner Notes:")
    if not all((date_text,label_number,personnel_text,tracks_text,location,producer)):
        raise RuntimeError("Rudy Van Gelder session page did not expose all expected labeled fields.")
    date_match=re.search(r"([A-Z][a-z]+),\s*([A-Z][a-z]+\s+\d{1,2},\s*\d{4})",date_text)
    if not date_match:
        date_match=re.search(r"([A-Z][a-z]+\s+\d{1,2},\s*\d{4})",date_text)
    if not date_match: raise RuntimeError("Rudy Van Gelder session date could not be parsed.")
    date_value=date_match.group(2) if date_match.lastindex and date_match.lastindex>=2 else date_match.group(1)
    from datetime import datetime
    session_date=datetime.strptime(date_value,"%B %d, %Y").date().isoformat()
    instrument_map={"d":"drums","tp":"trumpet","ts":"tenor saxophone","p":"piano","b":"bass"}
    personnel=[]
    for name,code in re.findall(r"([A-Z][A-Za-z .’'-]+?)\s+\((d|tp|ts|p|b)\)",personnel_text):
        personnel.append({"name":name.strip(),"instrument":instrument_map[code],"applicability":None,"raw":name+" ("+code+")"})
    if not personnel: raise RuntimeError("Rudy Van Gelder session personnel could not be parsed.")
    aliases=album.get("track_title_aliases",{})
    flat_tracks=norm(tracks_text)
    canonical_tracks=[]
    for canonical in album["tracks"]:
        candidates=[canonical]+aliases.get(canonical,[])
        if any(norm(candidate) in flat_tracks for candidate in candidates):
            canonical_tracks.append(canonical)
    if len(canonical_tracks)!=len(album["tracks"]):
        missing=[x for x in album["tracks"] if x not in canonical_tracks]
        raise RuntimeError("Rudy Van Gelder session tracklist did not confirm all pilot tracks: "+", ".join(missing))
    corroboration=None
    corroboration_error=None
    for source in album.get("corroborating_sources",[]):
        if source.get("source_id")=="jazzdisco":
            try:
                corroboration=fetch_jazzdisco_confirmation(session,source["url"],album)
            except Exception as exc:
                corroboration_error=f"{source['url']}: {type(exc).__name__}: {exc}"
            break
    label_parts=label_number.split()
    catalog_number=label_parts[-1] if len(label_parts)>1 else None
    label_name=" ".join(label_parts[:-1]) if len(label_parts)>1 else label_parts[0]
    release_assertions={"label":label_name,
                        "catalog_number":catalog_number,
                        "producer":producer,"recording_location":location}
    release_assertion_sources={
        "label":{"source_id":"rudyvangelder","url":url,"locator":"Label/Number"},
        "catalog_number":{"source_id":"rudyvangelder","url":url,"locator":"Label/Number"},
        "producer":{"source_id":"rudyvangelder","url":url,"locator":"Producer"},
        "recording_location":{"source_id":"rudyvangelder","url":url,"locator":"Location"},
    }
    venue=None
    normalized_location="Hackensack, New Jersey" if norm(location)=="hackensack" else location
    if corroboration:
        venue="Van Gelder Studio"
        release_assertions.update({"recording_studio":venue,"recording_location":"Hackensack, NJ",
                                   "original_release_year":"1958"})
        release_assertion_sources.update({
            "recording_studio":corroboration,"recording_location":corroboration,
            "original_release_year":corroboration,
        })
    return {"date":session_date,"date_precision":"day","personnel":personnel,
            "track_titles":canonical_tracks,"location":"Hackensack, NJ" if corroboration else normalized_location,
            "venue":venue,"label":label_name,
            "catalog_number":catalog_number,"producer":producer,
            "source_id":"rudyvangelder","source_url":url,
            "date_source_id":"rudyvangelder","date_source_url":url,
            "date_source_status":"verified","date_source_confidence":"high",
            "locator":"Rudy Van Gelder Discography RVG0541; Date/Personnel/Tracks",
            "match_status":"verified","personnel_status":"verified","confidence":"high",
            "review_status":"verified","release_assertions":release_assertions,
            "release_assertion_sources":release_assertion_sources,"corroboration":corroboration,
            "corroboration_error":corroboration_error,
            "match_rationale":("Specialist sessionography explicitly lists this date, personnel and all original-program track titles; Jazzdisco independently corroborates the studio, original issue and tracklist."
                if corroboration else
                "Primary Rudy Van Gelder sessionography explicitly lists this date, personnel and all original-program track titles; optional Jazzdisco corroboration was unavailable and is recorded separately.")}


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
    mbid=existing["musicbrainz_id"] if existing else None
    if not mbid:
        try:
            time.sleep(pause)
            response=session.get(MB+"/artist/",params={"query":f'artist:"{name}"',"limit":10,"fmt":"json"},timeout=45)
            response.raise_for_status()
            matches=[a for a in response.json().get("artists",[]) if norm(a.get("name"))==norm(name)]
            ids={a.get("id") for a in matches if a.get("id")}
            if len(ids)==1: mbid=next(iter(ids))
        except requests.RequestException as exc:
            print(f"MusicBrainz person lookup deferred for {name}: {exc}")
    if existing:
        pid=existing["id"]
    elif mbid:
        # A MusicBrainz artist may already exist under a different canonical name
        # or alias. Resolve by MBID before creating a deterministic local ID;
        # INSERT OR IGNORE alone can otherwise return an ID that was never inserted.
        by_mbid=db.execute("SELECT id,canonical_name FROM person WHERE musicbrainz_id=?",(mbid,)).fetchone()
        if by_mbid:
            pid=by_mbid["id"]
            if norm(by_mbid["canonical_name"]) != norm(name):
                db.execute("INSERT OR IGNORE INTO person_alias(person_id,alias,source_id) VALUES(?,?,?)",
                           (pid,name,SOURCE_ID))
        else:
            pid=stable_id("person",mbid)
            db.execute("INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",(pid,name,mbid))
            resolved=db.execute("SELECT id FROM person WHERE musicbrainz_id=?",(mbid,)).fetchone()
            if resolved:
                pid=resolved["id"]
    else:
        pid=stable_id("person","wikipedia:"+norm(name))
        db.execute("INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)",(pid,name))
    if mbid:
        db.execute("UPDATE person SET musicbrainz_id=COALESCE(musicbrainz_id,?) WHERE id=?",(mbid,pid))
        db.execute("""INSERT OR IGNORE INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("person-xid",mbid),"person",pid,"musicbrainz-artist",mbid,SOURCE_ID))
    return pid,mbid

def parse_iso_date(month, day, year):
    from datetime import datetime
    try:
        return datetime.strptime(f"{month} {day}, {year}","%B %d, %Y").date().isoformat()
    except ValueError:
        return None

def personnel_section_groups(wikitext):
    code=mwparserfromhell.parse(wikitext)
    groups=[]
    for section in code.get_sections(include_lead=False,include_headings=True):
        headings=section.filter_headings()
        if not headings or "personnel" not in clean(headings[0].title).casefold(): continue
        scope=None; rows=[]
        def flush():
            nonlocal rows,scope
            if not rows: return
            date_pattern=re.compile(r"(?:[A-Z][a-z]+,\s*)?([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})\s*\((?:Tracks?|tracks?)\s*([^)]+)\)")
            matches=list(date_pattern.finditer(scope or ""))
            if matches:
                for match in matches:
                    track_numbers=sorted({int(x) for x in re.findall(r"\d+",match.group(4))})
                    groups.append({"scope":scope,"date":parse_iso_date(match.group(1),match.group(2),match.group(3)),
                                   "track_numbers":track_numbers,"track_titles":[],"personnel":list(rows),
                                   "locator":"Personnel section; "+scope})
            else:
                groups.append({"scope":scope,"date":None,"track_numbers":[],"track_titles":[],
                               "personnel":list(rows),"locator":"Personnel section"+(": "+scope if scope else "")})
            rows=[]
        for line in str(section).splitlines():
            stripped=line.strip()
            if stripped.startswith(("*","#",";",":")):
                value=clean(stripped.lstrip("*#;: "))
                value=re.sub(r"\[\d+\]","",value).strip()
                match=re.match(r"^(.{2,90}?)\s*[–—-]\s*(.{2,100})$",value)
                if not match: continue
                name,instrument=match.group(1).strip(" *"),match.group(2).strip()
                terms=("trumpet","cornet","flugelhorn","saxophone","trombone","tuba","clarinet","flute","piccolo",
                       "piano","organ","keyboard","guitar","bass","drum","percussion","vibraphone","marimba",
                       "violin","viola","cello","harp","harmonica","banjo","mandolin","accordion","vocal","voice","strings")
                if not any(term in instrument.casefold() for term in terms): continue
                if any(x in instrument.casefold() for x in ("producer","engineer","photography","liner notes","mastering","reissue","design","artwork","supervision","coordination")): continue
                scope_match=re.search(r"\s+(except on|on)\s+(.+)$",instrument,re.I)
                applicability=(scope_match.group(1)+" "+scope_match.group(2)).strip() if scope_match else None
                clean_instrument=instrument[:scope_match.start()].strip() if scope_match else instrument
                rows.append({"name":name,"instrument":clean_instrument,"applicability":applicability,"raw":value})
            else:
                value=clean(stripped)
                if value and re.search(r"\b(?:18|19|20)\d{2}\b",value) and re.search(r"\btracks?\b",value,re.I):
                    flush(); scope=value
        flush()
    return groups

def recording_section_groups(wikitext):
    code=mwparserfromhell.parse(wikitext)
    out=[]
    for section in code.get_sections(include_lead=False,include_headings=True):
        headings=section.filter_headings()
        if not headings or clean(headings[0].title).casefold()!="recording": continue
        value=clean(str(section))
        default_year_match=re.search(r"\b(18|19|20)\d{2}\b",value)
        default_year=default_year_match.group(0) if default_year_match else None
        date_pattern=re.compile(r"\b(?:On|and on)\s+([A-Z][a-z]+)\s+(\d{1,2})(?:,\s*(\d{4}))?",re.I)
        matches=list(date_pattern.finditer(value))
        for index,match in enumerate(matches):
            year=match.group(3) or default_year
            if not year: continue
            date=parse_iso_date(match.group(1),match.group(2),year)
            if not date: continue
            segment=value[match.end():matches[index+1].start() if index+1<len(matches) else len(value)]
            if "track" not in segment.casefold() or "recorded" not in segment.casefold(): continue
            titles=re.findall(r'["“]([^"”]+)["”]',segment)
            if titles:
                out.append({"date":date,"track_titles":titles,"track_numbers":[],
                            "personnel":[],"locator":"Recording section; "+date})
    return out

def applies_to_track(entry, track_title):
    applicability=(entry.get("applicability") or "").strip()
    if not applicability: return True
    titles=[]
    for match in re.finditer(r'["“]([^"”]+)["”]',applicability):
        prefix=applicability[:match.start()].casefold().rstrip()
        if prefix.endswith("live version of"):
            continue
        titles.append(norm(match.group(1)))
    if not titles:
        remainder=re.sub(r"^(?:except on|on)\s+","",applicability,flags=re.I)
        remainder=re.sub(r"live version of\s+","",remainder,flags=re.I)
        remainder=re.sub(r"\bonly\b","",remainder,flags=re.I).strip()
        titles=[norm(x.strip(' "\'.,')) for x in re.split(r"\s+and\s+",remainder) if x.strip()]
    if applicability.casefold().startswith("except on"):
        return norm(track_title) not in titles
    if applicability.casefold().startswith("on "):
        return norm(track_title) in titles
    return True

def session_locator_for_group(group):
    base=group.get("date_source_locator") or group.get("locator","Personnel section")
    date=group.get("date") or "undated"
    tracks=group.get("track_titles") or []
    numbers=group.get("track_numbers") or []
    scope=("tracks: " + ", ".join(tracks)) if tracks else ("track numbers: " + ", ".join(map(str,numbers)))
    return base + "; " + date + "; " + scope


def insert_track_credit(db, recording_id, person_id, person_name, instrument, source_url, locator, session_id,
                       source_id="wikipedia", source_status="candidate", confidence="medium",
                       assertion_status="candidate"):
    if not person_id: return False
    person_row=db.execute("SELECT musicbrainz_id FROM person WHERE id=?",(person_id,)).fetchone()
    identity_key=person_row["musicbrainz_id"] if person_row and person_row["musicbrainz_id"] else person_id
    credit_id=stable_id("recording-credit",f"{recording_id}:{identity_key}:performer")
    role_note=f"Session-inherited: {instrument}"
    db.execute("""INSERT OR IGNORE INTO recording_credit
        (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
        VALUES(?,?,?,'performer',?,?,?,100)""",
        (credit_id,recording_id,person_id,person_name,role_note,source_status))
    if source_status=="verified":
        db.execute("UPDATE recording_credit SET source_status='verified' WHERE id=? AND source_status!='disputed'",
                   (credit_id,))
    existing_instrument=db.execute("SELECT id FROM instrument WHERE lower(name)=lower(?)",(instrument,)).fetchone()
    instrument_id=existing_instrument["id"] if existing_instrument else stable_id("instrument",norm(instrument))
    if not existing_instrument:
        db.execute("INSERT OR IGNORE INTO instrument(id,name) VALUES(?,?)",(instrument_id,instrument))
    db.execute("INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
               (credit_id,instrument_id))
    db.execute("""INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,source_locator,
         confidence,assertion_status,notes)
        VALUES(?,?,?,'session_inherited_performer',?,?,?,?,?,?,?)""",
        (stable_id("session-inherited-performer",f"{recording_id}:{person_id}:{instrument}:{session_id}"),
         "recording",recording_id,json.dumps({"name":person_name,"instrument":instrument},ensure_ascii=False),
         source_id,source_url,locator,confidence,assertion_status,
         "Track-level performer assignment derived from the cited session roster and explicit session-to-track association."))
    return True

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--manifest",default="data/pilot-albums.json")
    p.add_argument("--db",default="data/pilot.sqlite3")
    p.add_argument("--report",default="artifacts/pilot-hierarchical-research.json")
    p.add_argument("--pause",type=float,default=1.1)
    args=p.parse_args()
    manifest=json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    wiki=requests.Session(); wiki.headers["User-Agent"]="JazzRecordingAtlas/0.3 (https://github.com/matthew-monaco/jazz-recording-atlas)"
    mb=requests.Session(); mb.headers["User-Agent"]="JazzRecordingAtlas/0.3 (https://github.com/matthew-monaco/jazz-recording-atlas)"
    report={"albums":[],"summary":{"pagesProcessed":0,"personnelEntries":0,"sessionGroups":0,
        "linkedReleaseTracks":0,"trackLevelCredits":0,"unlinkedTracks":0,"errors":[]}}
    with sqlite3.connect(args.db) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT/"data/schema.sql").read_text(encoding="utf-8"))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('wikipedia','Wikipedia album articles','publication','https://en.wikipedia.org/','CC BY-SA 4.0',
            'https://creativecommons.org/licenses/by-sa/4.0/','Wikipedia contributors; article revision retained.',
            'Section-level personnel, session and track mapping evidence; article revision and locator retained.')""")
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('time-out-booklet','Time Out 50th Anniversary Piano Solos','publication',?,NULL,NULL,
            'Alfred Music Publishing Co., Inc.; Time Out 50th Anniversary Piano Solos (ISBN 0-7390-6233-6).',
            'Publisher-issued track listing with original-program track-by-track recording dates.')""",
            ("https://www.elargonauta.com/media/pdf/Muestra_86274_1.pdf",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('notnowmusic_official','Not Now Music official site','official_site',?,NULL,NULL,
            'Not Now Music official product listing; label-supplied album personnel and composition notes.',
            'Independent label source for Time Out quartet personnel and Take Five composer attribution.')""",
            ("https://www.notnowmusic.com/product/time-out-time-further-out/",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('jazzdisco','Jazzdisco sessionographies','discography',?,NULL,NULL,
            'Jazzdisco; sessionography reference.',
            'Specialist sessionographies for track-by-track recording dates, personnel, takes and original issue references.')""",
            ("https://www.jazzdisco.org/",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('milesdavis_official','Miles Davis Official Site','official_site',?,NULL,NULL,
            'Miles Davis official site; Legacy Edition liner-note material.',
            'Official session keys, original-program track mapping, personnel and session dates.')""",
            ("https://milesdavis.com/albums/kind-of-blue-legacy-edition/",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('qobuz_liner_notes','Kind of Blue Columbia reissue liner notes via Qobuz','publication',?,NULL,NULL,
            'Columbia Records liner notes reproduced with the Qobuz release listing.',
            'Track-specific Kind of Blue piano and alto saxophone personnel credits.')""",
            ("https://static.qobuz.com/goodies/28/000129082.pdf",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('rudyvangelder','Rudy Van Gelder Discography','discography',?,NULL,NULL,
            'Rudy Van Gelder Discography, session RVG0541.',
            'Session date, personnel, tracklist, label/catalog number, location and producer.')""",
            ("https://rudyvangelder.info/session/art-blakey-the-jazz-messengers-moanin-rudy-van-gelder-recording-session-rvg0541/",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('blue_note_official','Blue Note Records official site','official_site',?,NULL,NULL,
            'Blue Note Records; official label editorial feature.',
            'Track-by-track composition attribution for Art Blakey and the Jazz Messengers Moanin album.')""",
            ("https://www.bluenote.com/spotlight/art-blakey-the-jazz-messengers-moanin/",))
        db.execute("""INSERT OR IGNORE INTO source
            (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
            VALUES('sony_music_official','Sony Music official site','official_site',?,NULL,NULL,
            'Sony Music Entertainment; official Legacy Edition product listing.',
            'Original-program track durations for Kind of Blue Legacy Edition.')""",
            ("https://www.sonymusic.es/disco/kind-of-blue-legacy-edition/",))
        for album in manifest["albums"]:
            item={"album":album["album"],"page":album["source_page"],"personnel":[],"sessions":[],
                  "linkedTracks":0,"trackLevelCredits":0,"unlinkedTracks":[],"status":"ok"}
            try:
                title=unquote(album["source_page"].split("/wiki/")[-1]).replace("_"," ")
                specialist_session=None
                try:
                    page,rev,wikitext=fetch_page(wiki,title)
                    report["summary"]["pagesProcessed"]+=1
                except Exception:
                    if album.get("session_source",{}).get("source_id")!="rudyvangelder": raise
                    page={"title":album["album"],"pageid":0,"canonicalurl":album["session_source"]["url"]}
                    rev={"revid":0,"timestamp":None}; wikitext=""
                if album.get("session_source",{}).get("source_id")=="rudyvangelder":
                    specialist_session=fetch_rvg_session(wiki,album["session_source"]["url"],album)
                    roster=specialist_session["personnel"]
                    locators=[specialist_session["locator"]]
                    p_groups=[]
                else:
                    roster,locators=personnel_lines(wikitext)
                    p_groups=personnel_section_groups(wikitext)
                item.update({"pageTitle":page.get("title"),"pageId":page.get("pageid"),"revisionId":rev.get("revid"),
                             "revisionTimestamp":rev.get("timestamp"),"personnelSectionLocators":locators,
                             "personnel":roster})
                report["summary"]["personnelEntries"]+=len(roster)

                if album.get("original_release"):
                    original=album["original_release"]
                    pinned_mbid=album.get("musicbrainz_release_id")
                    candidates=db.execute("SELECT id FROM release WHERE musicbrainz_release_id=?",(pinned_mbid,)).fetchall() if (pinned_mbid and album.get("musicbrainz_release_is_original")) else []
                    release_id=(candidates[0]["id"] if len(candidates)==1 else
                        stable_id("pilot-original-release",
                            f"{album['album']}:{original['release_year']}:{original.get('catalog_number') or ''}"))
                else:
                    pinned_mbid=album.get("musicbrainz_release_id")
                    candidates=db.execute("SELECT id FROM release WHERE musicbrainz_release_id=?",(pinned_mbid,)).fetchall() if pinned_mbid else []
                    release_id=candidates[0]["id"] if len(candidates)==1 else None
                recorded=None; studio=None; label=None; producer=None
                if specialist_session:
                    recorded=specialist_session["date"]; studio=specialist_session["location"]
                    label=specialist_session["label"]; producer=specialist_session["producer"]
                for template in mwparserfromhell.parse(wikitext).filter_templates(recursive=True):
                    if norm(str(template.name)) in ("infobox album","infobox musical album"):
                        for param in template.params:
                            key=norm(str(param.name))
                            if key=="recorded": recorded=clean(param.value)
                            elif key in ("studio","studios"): studio=clean(param.value)
                            elif key in ("label","labels"): label=clean(param.value)
                            elif key=="producer": producer=clean(param.value)
                if not release_id: raise RuntimeError("Could not resolve the approved original/reference release row.")
                tracks=db.execute("""SELECT id,recording_id,track_title,disc_number,track_number
                    FROM release_track WHERE release_id=? ORDER BY disc_number,track_number""",(release_id,)).fetchall()
                expected_titles={norm(x):x for x in album["tracks"]}

                # Build the smallest session groups supported by explicit source mappings.
                groups=[]
                if album.get("track_session_map"):
                    source_info=album.get("track_session_source") or {}
                    use_track_map=True
                    if source_info.get("source_id")=="milesdavis_official":
                        try:
                            response=wiki.get(source_info["url"],timeout=45); response.raise_for_status()
                            official_text=html.unescape(re.sub(r"<[^>]+>"," ",response.text))
                            official_flat=re.sub(r"\s+"," ",official_text).casefold()
                            if "key to recordings" not in official_flat or any(norm(t) not in norm(official_flat) for t in album["tracks"]):
                                raise RuntimeError("Official Miles Davis page did not validate all original-program track/session references.")
                        except Exception as exc:
                            item.setdefault("specialistSourceErrors",[]).append(f"{source_info['url']}: {exc}")
                            use_track_map=False
                    elif source_info.get("source_id")=="jazzdisco":
                        try:
                            verified=fetch_jazzdisco_track_map(wiki,source_info["url"],album,album["track_session_map"])
                            source_info={**source_info,"match_status":"verified","date_source_status":"verified",
                                         "date_source_confidence":"high","confidence":"high",
                                         "verification_locator":verified["locator"]}
                        except Exception as exc:
                            item.setdefault("specialistSourceErrors",[]).append(f"{source_info['url']}: {exc}")
                            use_track_map=False
                    if use_track_map:
                        for mapped in album["track_session_map"]:
                            groups.append({"date":mapped["date"],"date_precision":"day",
                                "track_titles":mapped["tracks"],"track_numbers":[],
                                "personnel":mapped.get("personnel") or roster,
                                "locator":source_info.get("verification_locator") or source_info.get("locator","Track/date mapping from cited source"),
                                "date_source_id":source_info.get("date_source_id",source_info.get("source_id","time-out-booklet")),
                                "date_source_url":source_info.get("date_source_url") or source_info.get("url"),
                                "date_source_locator":source_info.get("date_source_locator") or source_info.get("locator"),
                                "verification_source_url":source_info.get("url") if source_info.get("verification_locator") else None,
                                "verification_locator":source_info.get("verification_locator"),
                                "source_id":(source_info.get("personnel_source_id") or source_info.get("source_id","wikipedia")),
                                "source_url":(source_info.get("personnel_source_url") or source_info.get("url") or page.get("canonicalurl") or album["source_page"]),
                                "date_source_confidence":source_info.get("date_source_confidence",source_info.get("confidence","medium")),
                                "date_source_status":source_info.get("date_source_status",source_info.get("match_status","candidate")),
                                "match_status":source_info.get("match_status","candidate"),
                                "match_rationale":"Cited booklet or official source explicitly maps original-program track titles to session dates.",
                                "confidence":source_info.get("confidence","medium"),
                                "personnel_status":(source_info.get("match_status","candidate") if mapped.get("personnel") else
                                    source_info.get("personnel_status",source_info.get("match_status","candidate"))),
                                "personnel_confidence":(source_info.get("confidence","medium") if mapped.get("personnel") else
                                    source_info.get("personnel_confidence",source_info.get("confidence","medium"))),
                                "review_status":source_info.get("review_status",
                                    "verified" if source_info.get("match_status")=="verified" and
                                    (source_info.get("match_status") if mapped.get("personnel") else
                                     source_info.get("personnel_status",source_info.get("match_status")))=="verified" else "candidate")})
                elif specialist_session:
                    groups.append(specialist_session)
                    item["specialistSource"]={"sourceId":specialist_session["source_id"],"url":specialist_session["source_url"],
                                              "locator":specialist_session["locator"],"date":specialist_session["date"]}
                    if specialist_session.get("corroboration_error"):
                        item.setdefault("specialistSourceErrors",[]).append(specialist_session["corroboration_error"])
                else:
                    rec_groups=recording_section_groups(wikitext)
                    if rec_groups:
                        for g in rec_groups:
                            matching_personnel=next((pg for pg in p_groups if pg.get("date")==g.get("date") and pg.get("personnel")),None)
                            g["personnel"]=matching_personnel["personnel"] if matching_personnel else roster
                            if matching_personnel:
                                g["locator"]=(g.get("locator","Recording section")+"; "+matching_personnel.get("locator","Personnel section"))
                            g["source_id"]="wikipedia"; g["source_url"]=page.get("canonicalurl") or album["source_page"]
                            g["personnel_status"]="candidate"; g["confidence"]="medium"
                            g["match_status"]="candidate"; g["date_source_id"]="wikipedia"
                            g["date_source_url"]=page.get("canonicalurl") or album["source_page"]
                            g["date_source_status"]="candidate"; g["date_source_confidence"]="medium"
                            g["match_rationale"]="Recording section explicitly associates track titles with a date; personnel section supplies session roster."
                            groups.append(g)
                    else:
                        explicit=[g for g in p_groups if g.get("track_numbers")]
                        if explicit:
                            for g in explicit:
                                # Exclude alternate takes and expanded-edition track numbers outside the approved LP program.
                                numbers=[n for n in g["track_numbers"] if 1 <= n <= len(album["tracks"])]
                                if numbers:
                                    groups.append({**g,"track_numbers":numbers,"date_source_id":"wikipedia",
                                        "date_source_url":page.get("canonicalurl") or album["source_page"]})
                        else:
                            session_date,precision=parse_recorded_period(recorded)
                            session_source=album.get("session_source") or {}
                            groups.append({"date":session_date,"date_precision":precision,
                                "track_titles":album["tracks"],"track_numbers":[],"personnel":roster,
                                "locator":session_source.get("locator","Personnel section; album/session roster"),
                                "date_source_id":session_source.get("source_id","wikipedia"),
                                "date_source_url":session_source.get("url") or page.get("canonicalurl") or album["source_page"],
                                "date_source_confidence":session_source.get("date_source_confidence",session_source.get("confidence","medium")),
                                "date_source_status":session_source.get("date_source_status",session_source.get("match_status","candidate")),
                                "personnel_status":specialist_session.get("personnel_status","verified") if specialist_session else session_source.get("personnel_status","candidate"),
                                "personnel_confidence":specialist_session.get("confidence","high") if specialist_session else session_source.get("personnel_confidence","medium"),
                                "match_status":specialist_session.get("match_status","candidate") if specialist_session else session_source.get("match_status","candidate"),
                                "confidence":specialist_session.get("confidence","high") if specialist_session else session_source.get("confidence","medium")})
                linked_recording_ids=set()
                for group_index,group in enumerate(groups,1):
                    group_roster=group.get("personnel") or roster
                    if not group_roster: continue
                    session_date=group.get("date")
                    date_precision=group.get("date_precision") or ("day" if session_date and len(session_date)==10 else "year" if session_date else "unknown")
                    session_id=stable_id("wikipedia-session",
                        f"{page['pageid']}:{rev['revid']}:{session_date or 'undated'}:{group.get('locator','')}:{group_index}")
                    source_id=group.get("source_id","wikipedia")
                    source_url=group.get("source_url") or page.get("canonicalurl") or album["source_page"]
                    session_source_id=group.get("date_source_id",source_id)
                    session_source_url=group.get("date_source_url") or source_url
                    session_locator=session_locator_for_group(group)
                    session_notes={"recordedText":recorded,"studio":group.get("venue") or studio,
                                   "producer":group.get("producer") or producer,"scope":group.get("scope"),
                                   "trackTitles":group.get("track_titles"),"trackNumbers":group.get("track_numbers"),
                                   "dateSource":session_source_url,"dateSourceLocator":session_locator,
                                   "personnelSource":source_url,"specialistVerificationSource":group.get("verification_source_url"),
                                   "specialistVerificationLocator":group.get("verification_locator"),
                                   "specialistFields":group.get("release_assertions")}
                    db.execute("""INSERT OR IGNORE INTO recording_session
                        (id,source_id,source_url,source_locator,leader,session_date,session_date_precision,
                         location,venue,label,personnel_raw,notes_raw,report_metadata,confidence,review_status)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (session_id,session_source_id,session_source_url,session_locator,
                         album["artist"],session_date,date_precision,
                         group.get("location") or ("Hackensack, New Jersey" if album["album"]=="Moanin'" else "New York City"),
                         group.get("venue") or studio,group.get("label") or label,json.dumps(group_roster,ensure_ascii=False),
                         json.dumps([session_notes],ensure_ascii=False),
                         json.dumps({"pageId":page["pageid"],"revisionId":rev["revid"],
                                     "scope":group.get("scope"),"sourceId":session_source_id,"personnelSourceId":source_id},ensure_ascii=False),
                         group.get("confidence","medium"),group.get("review_status","verified" if group.get("match_status")=="verified" else "candidate")))
                    if release_id and group.get("release_assertions"):
                        if group.get("label"):
                            db.execute("UPDATE release SET label=COALESCE(label,?) WHERE id=?",(group["label"],release_id))
                        for field_name,value in group["release_assertions"].items():
                            if not value: continue
                            source_spec=group.get("release_assertion_sources",{}).get(field_name,{})
                            assertion_source_id=source_spec.get("source_id",source_id)
                            assertion_source_url=source_spec.get("url",source_url)
                            assertion_locator=source_spec.get("locator",group.get("locator","Specialist sessionography"))
                            db.execute("""INSERT OR IGNORE INTO source_assertion
                                (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                                 source_locator,confidence,assertion_status,notes)
                                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                                (stable_id("specialist-release-field",f"{release_id}:{field_name}:{assertion_source_id}"),
                                 "release",release_id,field_name,str(value),assertion_source_id,assertion_source_url,
                                 assertion_locator,group.get("confidence","medium"),
                                 group.get("match_status","candidate"),
                                 "Specialist source assertion retained independently from the album article."))
                    person_ids={}
                    for order,entry in enumerate(group_roster,1):
                        try:
                            pid,_=mb_person(db,mb,entry["name"],args.pause)
                        except requests.RequestException as exc:
                            pid=None
                            item.setdefault("personResolutionErrors",[]).append(
                                {"name":entry["name"],"error":f"{type(exc).__name__}: {exc}"})
                        person_ids[norm(entry["name"])]=pid
                        db.execute("""INSERT OR IGNORE INTO recording_session_personnel
                            (id,session_id,person_id,person_name,instrument,applicability_text,source_status,display_order)
                            VALUES(?,?,?,?,?,?,?,?)""",
                            (stable_id("session-personnel",f"{session_id}:{norm(entry['name'])}:{norm(entry['instrument'])}"),
                             session_id,pid,entry["name"],entry["instrument"],entry.get("applicability"),
                             group.get("personnel_status","candidate"),order))

                    if group.get("track_titles"):
                        wanted={norm(x) for x in group["track_titles"]}
                        matched_tracks=[t for t in tracks if norm(t["track_title"]) in wanted and norm(t["track_title"]) in expected_titles]
                    elif group.get("track_numbers"):
                        wanted=set(group["track_numbers"])
                        matched_tracks=[t for t in tracks if t["disc_number"]==1 and t["track_number"] in wanted
                                        and norm(t["track_title"]) in expected_titles]
                    else:
                        matched_tracks=[t for t in tracks if norm(t["track_title"]) in expected_titles]
                    for track in matched_tracks:
                        if not track["recording_id"]: continue
                        rid=track["recording_id"]; linked_recording_ids.add(rid)
                        rationale=("Exact title/date association from the Wikipedia Recording section."
                            if group.get("track_titles") else
                            "Exact original-program track number in the Wikipedia Personnel section."
                            if group.get("track_numbers") else
                            "Original-program track belongs to the album's documented single session/roster.")
                        db.execute("""INSERT OR IGNORE INTO recording_session_track
                            (id,session_id,recording_id,source_track_title,track_position,source_locator,
                             match_status,match_rationale)
                            VALUES(?,?,?,?,?,?,?,?)""",
                            (stable_id("wiki-session-track",f"{session_id}:{track['id']}"),session_id,rid,
                             track["track_title"],f"{track['disc_number']}.{track['track_number']}",
                             session_locator,
                             group.get("match_status","candidate"),
                             group.get("match_rationale") or rationale))
                        if session_date:
                            new_precision="day" if len(session_date)==10 else "year"
                            db.execute("""UPDATE recording SET
                                recording_date=CASE WHEN recording_date IS NULL OR (recording_date_precision='year' AND ?='day') THEN ? ELSE recording_date END,
                                recording_date_precision=CASE WHEN recording_date IS NULL OR (recording_date_precision='year' AND ?='day') THEN ? ELSE recording_date_precision END,
                                recording_date_confidence=CASE WHEN recording_date IS NULL OR (recording_date_precision='year' AND ?='day') THEN ? ELSE recording_date_confidence END
                                WHERE id=?""",(new_precision,session_date,new_precision,new_precision,new_precision,
                                              group.get("confidence","medium"),rid))
                            date_source_id=group.get("date_source_id",source_id)
                            date_source_url=group.get("date_source_url") or source_url
                            date_source_confidence=group.get("date_source_confidence",group.get("confidence","medium"))
                            date_source_status=group.get("date_source_status",group.get("match_status","candidate"))
                            db.execute("""INSERT OR IGNORE INTO source_assertion
                                (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,source_locator,
                                 confidence,assertion_status,notes)
                                VALUES(?, 'recording', ?, 'recording_date', ?, ?, ?, ?, ?, ?, ?)""",
                                (stable_id("session-date-evidence",f"{rid}:{session_id}:{session_date}"),
                                 rid,session_date,date_source_id,date_source_url,session_locator,
                                 date_source_confidence,
                                 "accepted" if date_source_status=="verified" else "candidate",
                                 "Recording date attached through an explicit session-to-track source mapping."))
                        for entry in group_roster:
                            if not applies_to_track(entry,track["track_title"]): continue
                            pid=person_ids.get(norm(entry["name"]))
                            if insert_track_credit(db,rid,pid,entry["name"],entry["instrument"],source_url,
                                                    group.get("locator","Personnel section"),session_id,
                                                    source_id,group.get("personnel_status","candidate"),
                                                    group.get("personnel_confidence",group.get("confidence","medium")),
                                                    "accepted" if group.get("personnel_status")=="verified" else "candidate"):
                                item["trackLevelCredits"]+=1
                    item["sessions"].append({"sessionId":session_id,"date":session_date,
                        "datePrecision":date_precision,"trackTitles":[t["track_title"] for t in matched_tracks],
                        "personnel":[{"name":x["name"],"instrument":x["instrument"],"applicability":x.get("applicability")} for x in group_roster],
                        "sourceLocator":group.get("locator"),"sourceId":source_id,"sourceUrl":source_url,
                        "matchStatus":group.get("match_status","candidate")})
                    report["summary"]["sessionGroups"]+=1
                # Recording-level duration fallback from an official release listing; retain its edition provenance.
                if album.get("track_durations_ms"):
                    duration_source=album.get("duration_source") or {}
                    duration_source_id=duration_source.get("source_id","wikipedia")
                    duration_source_url=duration_source.get("url") or page.get("canonicalurl") or album["source_page"]
                    for track_title,duration_ms in album["track_durations_ms"].items():
                        for target in tracks:
                            if norm(target["track_title"])!=norm(track_title) or not target["recording_id"]: continue
                            db.execute("UPDATE recording SET duration_ms=COALESCE(duration_ms,?) WHERE id=?",
                                       (int(duration_ms),target["recording_id"]))
                            db.execute("""INSERT OR IGNORE INTO source_assertion
                                (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                                 source_locator,confidence,assertion_status,notes)
                                VALUES(?,?,?,'duration_ms',?,?,?,?,?,?,?)""",
                                (stable_id("recording-duration-source",f"{target['recording_id']}:{duration_source_id}"),
                                 "recording",target["recording_id"],str(duration_ms),duration_source_id,duration_source_url,
                                 duration_source.get("locator","Official release track listing"),
                                 duration_source.get("confidence","medium"),
                                 "accepted" if duration_source.get("status")=="verified" else "candidate",
                                 duration_source.get("notes","Recording duration sourced from a cited release listing.")))
                # Explicit work/composer credits from the label's own track-by-track album notes.
                credit_maps=[]
                for track_title,names in album.get("track_composers",{}).items():
                    credit_maps.append((track_title,names,"composer"))
                for track_title,names in album.get("track_lyricists",{}).items():
                    credit_maps.append((track_title,names,"lyricist"))
                if credit_maps:
                    composer_source=album.get("composer_source") or {}
                    composer_source_id=composer_source.get("source_id","wikipedia")
                    composer_source_url=composer_source.get("url") or page.get("canonicalurl") or album["source_page"]
                    composer_status=composer_source.get("status","candidate")
                    composer_assertion_status="accepted" if composer_status=="verified" else composer_status
                    composer_confidence=composer_source.get("confidence","medium")
                    for track_title,credit_names,credit_role in credit_maps:
                        target_tracks=[t for t in tracks if norm(t["track_title"])==norm(track_title) and t["recording_id"]]
                        for target in target_tracks:
                            rid=target["recording_id"]
                            existing_works=db.execute("""SELECT mw.id,mw.canonical_title FROM recording_work rw
                                JOIN musical_work mw ON mw.id=rw.work_id WHERE rw.recording_id=?""",(rid,)).fetchall()
                            exact_work=next((w for w in existing_works if norm(w["canonical_title"])==norm(track_title)),None)
                            if exact_work:
                                work_id=exact_work["id"]
                            elif len(existing_works)==1:
                                work_id=existing_works[0]["id"]
                            else:
                                work_id=stable_id("work","local-composition:"+norm(track_title))
                                db.execute("""INSERT OR IGNORE INTO musical_work(id,canonical_title,work_type,notes)
                                    VALUES(?,?,'composition',?)""",
                                    (work_id,track_title,"Work identity sourced from official Blue Note track-by-track album notes."))
                            db.execute("""INSERT OR IGNORE INTO recording_work(recording_id,work_id,work_order,relationship)
                                VALUES(?,?,1,'performance')""",(rid,work_id))
                            for credit_name in credit_names:
                                try:
                                    credit_person_id,_=mb_person(db,mb,credit_name,args.pause)
                                except requests.RequestException as exc:
                                    credit_person_id=None
                                    item.setdefault("personResolutionErrors",[]).append(
                                        {"name":credit_name,"error":f"{type(exc).__name__}: {exc}"})
                                if credit_person_id:
                                    db.execute("""INSERT OR IGNORE INTO work_credit(id,work_id,person_id,role,source_status)
                                        VALUES(?,?,?,?,?)""",
                                        (stable_id("work-credit",f"{work_id}:{credit_person_id}:{credit_role}"),
                                         work_id,credit_person_id,credit_role,composer_status))
                                if composer_status=="verified":
                                    db.execute("""UPDATE work_credit SET source_status='verified'
                                        WHERE work_id=? AND person_id=? AND role=? AND source_status='candidate'""",
                                        (work_id,credit_person_id,credit_role))
                                db.execute("""INSERT OR IGNORE INTO source_assertion
                                    (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                                     source_locator,confidence,assertion_status,notes)
                                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                                    (stable_id("work-credit-source",f"{work_id}:{credit_name}:{composer_source_id}:{credit_role}"),
                                     "work",work_id,credit_role,credit_name,composer_source_id,composer_source_url,
                                     composer_source.get("locator","Track-by-track composition credits"),
                                     composer_confidence,composer_assertion_status,
                                     f"{credit_role.title()} attribution stated in the record label's official album feature."))
                if roster:
                    roster_source_id=specialist_session.get("source_id") if specialist_session else (
                        album.get("track_session_source",{}).get("personnel_source_id") or
                        album.get("track_session_source",{}).get("source_id") or "wikipedia")
                    roster_source_url=specialist_session.get("source_url") if specialist_session else (
                        album.get("track_session_source",{}).get("personnel_source_url") or
                        album.get("track_session_source",{}).get("url") or page.get("canonicalurl") or album["source_page"])
                    roster_locator=specialist_session.get("locator") if specialist_session else (album.get("track_session_source",{}).get("personnel_locator") or "Personnel section")
                    roster_source_status=specialist_session.get("personnel_status","verified") if specialist_session else album.get("track_session_source",{}).get("personnel_status","candidate")
                    roster_assertion_status="accepted" if roster_source_status=="verified" else roster_source_status
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (stable_id("personnel-roster",f"{roster_source_id}:{release_id}:{page['pageid']}:{rev['revid']}"),
                         "release",release_id,"personnel_roster",json.dumps(roster,ensure_ascii=False),
                         roster_source_id,roster_source_url,roster_locator,
                         specialist_session.get("confidence","high") if specialist_session else "medium",
                         roster_assertion_status,
                         json.dumps({"pageId":page["pageid"],"revisionId":rev["revid"]},ensure_ascii=False)))
                if label: db.execute("UPDATE release SET label=COALESCE(label,?) WHERE id=?",(label,release_id))
                for field_name,value in (("recorded_period",recorded),("studio",studio),("producer",producer),("label",label)):
                    if not value: continue
                    field_source_id=specialist_session.get("source_id") if specialist_session else "wikipedia"
                    field_source_url=specialist_session.get("source_url") if specialist_session else (page.get("canonicalurl") or album["source_page"])
                    field_locator=specialist_session.get("locator") if specialist_session else "Album infobox"
                    field_confidence=specialist_session.get("confidence","high") if specialist_session else "medium"
                    field_status=specialist_session.get("match_status","verified") if specialist_session else "candidate"
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (stable_id("album-field",f"{field_source_id}:{release_id}:{field_name}"),
                         "release",release_id,field_name,value,field_source_id,field_source_url,
                         field_locator,field_confidence,"accepted" if field_status=="verified" else "candidate",
                         json.dumps({"pageId":page["pageid"],"revisionId":rev["revid"]},ensure_ascii=False)))
                expected_norm={norm(x) for x in album["tracks"]}
                linked_norm={norm(t["track_title"]) for t in tracks if t["recording_id"] and norm(t["track_title"]) in expected_norm
                             and t["recording_id"] in linked_recording_ids}
                item["linkedTracks"]=len(linked_norm)
                item["unlinkedTracks"]=[x for x in album["tracks"] if norm(x) not in linked_norm]
                report["summary"]["linkedReleaseTracks"]+=item["linkedTracks"]
                report["summary"]["trackLevelCredits"]+=item["trackLevelCredits"]
                report["summary"]["unlinkedTracks"]+=len(item["unlinkedTracks"])
                db.commit()
            except Exception as exc:
                item["status"]="error"; item["error"]=f"{type(exc).__name__}: {exc}"
                item["traceback"]=traceback.format_exc()
                print(item["traceback"])
                report["summary"]["errors"].append({"album":album["album"],"error":item["error"]})
            report["albums"].append(item)
            print(f"{item['status'].upper()} {album['album']}: {len(item.get('personnel',[]))} personnel; "
                  f"{item['linkedTracks']} track links; {item['trackLevelCredits']} track credits")
    out=Path(args.report); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))

if __name__=="__main__": main()
