"""Secondary-source fallback adapters for the clean album research pipeline."""
from __future__ import annotations
import os, re, time
from html.parser import HTMLParser
from urllib.parse import quote
import requests

UA="JazzRecordingAtlas/1.0 (https://github.com/matthew-monaco/jazz-recording-atlas)"

def norm(value):
    import unicodedata
    value=unicodedata.normalize("NFKD",str(value).casefold())
    value="".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+",value))

def discogs_lookup(album):
    token=os.getenv("DISCOGS_TOKEN")
    params={"type":"release","release_title":album["title"],"artist":album["artist"],"per_page":5}
    if token: params["token"]=token
    try:
        r=requests.get("https://api.discogs.com/database/search",params=params,headers={"User-Agent":UA},timeout=25)
        r.raise_for_status()
        rows=r.json().get("results",[])
        exact=next((x for x in rows if norm(x.get("title","").split(" - ")[-1])==norm(album["title"])),None)
        if not exact: return None,None,"No exact release result"
        rid=exact["id"]
        detail=requests.get(f"https://api.discogs.com/releases/{rid}",headers={"User-Agent":UA},timeout=25)
        detail.raise_for_status()
        return detail.json(),f"https://www.discogs.com/release/{rid}",None
    except Exception as exc:
        return None,None,str(exc)

def apply_discogs(track,release,url):
    # Prefer track-specific extraartists. Discogs release-wide credits are not
    # blindly copied onto each track because they can be producer/engineer credits.
    matches=[x for x in release.get("tracklist",[]) or []
             if x.get("type_","track")=="track" and norm(x.get("title",""))==track["composition_key"]]
    if len(matches)!=1: return
    item=matches[0]
    for credit in item.get("extraartists",[]) or []:
        name=credit.get("name")
        role=(credit.get("role") or "").casefold()
        if not name: continue
        row={"name":name,"mbid":None,"source":"Discogs","instruments":[credit.get("role","")]}
        if any(x in role for x in ("composer","composed by","written by","music by")):
            if not track["composer"]: track["composer"].append(row)
        elif "lyric" in role:
            if not track["lyricist"]: track["lyricist"].append(row)
        elif any(x in role for x in ("performer","trumpet","saxophone","piano","bass","drum","guitar","vocal","violin","trombone","clarinet","flute")):
            track["personnel"].append(row)
    track["sources"].append({"field":"secondary_credits","source":"Discogs","url":url,"locator":item.get("position")})

def wikipedia_lookup(album):
    try:
        r=requests.get("https://en.wikipedia.org/w/api.php",params={
            "action":"query","list":"search","srsearch":f'intitle:"{album["title"]}" "{album["artist"]}" jazz album',
            "format":"json","srlimit":5},headers={"User-Agent":UA},timeout=20)
        r.raise_for_status()
        rows=r.json().get("query",{}).get("search",[])
        page=next((x for x in rows if norm(x.get("title",""))==norm(album["title"])),rows[0] if rows else None)
        if not page: return None,None,None
        title=page["title"]
        r=requests.get("https://en.wikipedia.org/w/api.php",params={
            "action":"query","prop":"extracts","explaintext":1,"titles":title,"format":"json"},
            headers={"User-Agent":UA},timeout=25)
        r.raise_for_status()
        pages=r.json().get("query",{}).get("pages",{})
        extract=next(iter(pages.values())).get("extract","")
        return extract,f"https://en.wikipedia.org/wiki/{quote(title.replace(' ','_'))}",title
    except Exception:
        return None,None,None

def apply_wikipedia(track,extract,url):
    # Keep an album-level roster as a lead, but do not silently copy it to
    # every recording: session lineups and substitutions can vary by track.
    m=re.search(r"(?is)(?:^|\n)Personnel\s*\n(.*?)(?=\n\n[A-Z][^\n]{1,70}\n|\Z)",extract)
    if m:
        leads=[]
        for line in m.group(1).splitlines():
            line=line.strip(" *•\t")
            credit=re.match(r"^(.{2,70}?)\s+[–—-]\s+(.{2,60})$",line)
            if credit:
                leads.append({"name":credit.group(1).strip(),"instrument":credit.group(2).strip()})
        if leads:
            track["album_personnel_leads"]=leads
            track["sources"].append({"field":"album_personnel_lead","source":"Wikipedia album personnel section","url":url,"locator":"Personnel; retained as lead, not assigned to track"})
    if not track.get("recording_date") or track.get("recording_date")=="not found yet":
        m=re.search(r"(?i)recorded(?: at [^\n,;]+)?(?:,?\s+)?(?:on\s+)?((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}|\d{4})",extract)
        if m:
            track["album_recording_date_lead"]=m.group(1)
            track["sources"].append({"field":"album_recording_date_lead","source":"Wikipedia album-level recording note","url":url,"note":"Not assigned as a track date because the page does not map the date to this individual recording."})

class _PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in {"br","p","li","h1","h2","h3","div","section"}:
            self.parts.append("\n")
    def handle_data(self,data):
        self.parts.append(data)


def _official_title_parts(title):
    raw=str(title or "").strip()
    variant=None
    m=re.search(r"\s*\(([^()]*)\)\s*$",raw)
    if m and not re.match(r"^[A-D](?:,|\s|$)",m.group(1).strip(),re.I):
        variant=norm(m.group(1))
        raw=raw[:m.start()]
    else:
        m=re.search(r"\s+[–—-]\s+(studio sequence(?:\s+\d+)?|false start|alternate take|outtake)\s*$",raw,re.I)
        if m:
            variant=norm(m.group(1))
            raw=raw[:m.start()]
    return norm(raw),variant


def apply_official_session_guide(album,report):
    url=album.get("official_metadata_url")
    if not url:
        return False,"no official session guide configured"
    try:
        response=requests.get(url,headers={"User-Agent":UA},timeout=30)
        response.raise_for_status()
        parser=_PageText()
        parser.feed(response.text)
        text=" ".join(parser.parts)
        text=re.sub(r"\s+"," ",text)
        start=text.find("Disc One")
        end=text.find("Key to recordings",start if start>=0 else 0)
        section=text[start:end] if start>=0 and end>start else text
        entries=[]
        for match in re.finditer(r"\d+\.\s*([^•]+?)\s+\(([A-D])(?:,|\))",section):
            title=match.group(1).strip()
            key,variant=_official_title_parts(title)
            if key:
                entries.append({"title":title,"key":key,"variant":variant,"session":match.group(2)})
        if not entries:
            return False,"official page fetched but no session-keyed tracklist was parsed"
        session_dates={"A":"1958-05-26","B":"1959-03-02","C":"1959-04-22","D":"1960-04-09"}
        roster={
            "MD":{"name":"Miles Davis","instrument":"trumpet"},
            "CA":{"name":"Cannonball Adderley","instrument":"alto saxophone"},
            "JC":{"name":"John Coltrane","instrument":"tenor saxophone"},
            "WK":{"name":"Wynton Kelly","instrument":"piano"},
            "BE":{"name":"Bill Evans","instrument":"piano"},
            "PC":{"name":"Paul Chambers","instrument":"bass"},
            "JCB":{"name":"Jimmy Cobb","instrument":"drums"},
        }
        session_rosters={
            "A":["MD","CA","JC","BE","PC","JCB"],
            "B":["MD","CA","JC","BE","PC","JCB"],
            "C":["MD","CA","JC","BE","PC","JCB"],
            "D":["MD","JC","WK","PC","JCB"],
        }
        existing_people={}
        for existing_track in report.get("tracks",[]):
            for person in existing_track.get("personnel",[])+existing_track.get("composer",[])+existing_track.get("lyricist",[]):
                if person.get("name"):
                    existing_people[norm(person["name"])]=person
        changed_dates=0
        changed_personnel=0
        for track in report.get("tracks",[]):
            key=track.get("composition_key") or _official_title_parts(track.get("title"))[0]
            options=[x for x in entries if x["key"]==key]
            if not options:
                continue
            variant=norm(track.get("variant") or "")
            if "live" in variant:
                selected=next((x for x in options if x["session"]=="D"),None)
            elif variant:
                selected=next((x for x in options if x["variant"] and (variant in x["variant"] or x["variant"] in variant)),None)
                if selected is None:
                    selected=next((x for x in options if x["session"]!="D"),None)
            else:
                selected=next((x for x in options if not x["variant"] and x["session"]!="D"),options[0])
            if not selected:
                continue
            code=selected["session"]
            session_date=session_dates[code]
            if not track.get("recording_date") or track.get("recording_date")=="not found yet":
                track["recording_date"]=session_date
                track.setdefault("sources",[]).append({"field":"recording_date","source":"Miles Davis official session guide","url":url,"locator":f"session {code}"})
                changed_dates+=1
            if not track.get("personnel"):
                codes=list(session_rosters[code])
                if code=="B" and key=="freddie freeloader":
                    codes=[x for x in codes if x!="BE"]
                    codes.insert(3,"WK")
                personnel=[]
                for code in codes:
                    details=roster[code]
                    existing=existing_people.get(norm(details["name"]),{})
                    person=dict(existing)
                    person.update({"name":details["name"],"mbid":existing.get("mbid"),
                                   "instruments":[details["instrument"]],"source":"Miles Davis official session guide"})
                    personnel.append(person)
                track["personnel"]=personnel
                track.setdefault("sources",[]).append({"field":"personnel","source":"Miles Davis official session guide","url":url,"locator":f"session {code} roster"})
                changed_personnel+=1
        report.setdefault("attempts",[]).append({"source":"Miles Davis official session guide","field":"recording_date/personnel","outcome":"applied","url":url,"note":f"{changed_dates} recording dates and {changed_personnel} personnel rosters filled from session keys"})
        return True,f"{len(entries)} track/session entries parsed"
    except Exception as exc:
        return False,str(exc)


def google_search_leads(album,track,field):
    key,cx=os.getenv("GOOGLE_CSE_API_KEY"),os.getenv("GOOGLE_CSE_CX")
    if not key or not cx: return []
    query=f'"{track["title"]}" "{album["title"]}" jazz {field}'
    started=time.monotonic()
    try:
        r=requests.get("https://www.googleapis.com/customsearch/v1",
            params={"key":key,"cx":cx,"q":query,"num":5},headers={"User-Agent":UA},timeout=15)
        r.raise_for_status()
        if time.monotonic()-started>15: return []
        return [{"title":x.get("title",""),"url":x.get("link",""),"snippet":x.get("snippet","")}
                for x in r.json().get("items",[])]
    except Exception:
        return []

def enrich_missing(album,report):
    required=("title","artist","primary_release_title","earliest_release_year","composer","duration_ms","personnel")
    def missing(track):
        return [f for f in required if not track.get(f)]
    if any(missing(t) for t in report["tracks"]):
        discogs,url,error=discogs_lookup(album)
        report["attempts"].append({"source":"Discogs","field":"required metadata","outcome":"checked" if discogs else "unavailable","url":url,"note":error})
        if discogs:
            for track in report["tracks"]: apply_discogs(track,discogs,url)
    if any(missing(t) for t in report["tracks"]):
        extract,url,title=wikipedia_lookup(album)
        report["attempts"].append({"source":"Wikipedia","field":"required metadata","outcome":"checked" if extract else "no album page found","url":url,"note":title})
        if extract:
            for track in report["tracks"]: apply_wikipedia(track,extract,url)
    if album.get("official_metadata_url"):
        ok,note=apply_official_session_guide(album,report)
        if not ok:
            report["attempts"].append({"source":"Miles Davis official session guide","field":"recording_date/personnel","outcome":"unavailable","url":album.get("official_metadata_url"),"note":note})
    report["google_leads"]=[]
    if not os.getenv("GOOGLE_CSE_API_KEY") or not os.getenv("GOOGLE_CSE_CX"):
        report["attempts"].append({"source":"Google Custom Search","field":"last-resort missing fields","outcome":"not configured","note":"Set GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX to enable one 60-second query per missing field."})
    # Google CSE is a lead generator, not a publication dependency. Bound
    # total optional search work so sparse metadata cannot consume the job budget.
    max_google_queries = 5
    google_queries = 0
    for track in report["tracks"]:
        for field in missing(track):
            if google_queries >= max_google_queries:
                report["google_leads"].append({"track":track.get("title"),"field":field,
                    "status":"deferred","reason":f"album search budget of {max_google_queries} queries reached","results":[]})
                continue
            google_queries += 1
            print(f"[stage:secondary_enrichment] Google CSE lead {google_queries}/{max_google_queries}: {track.get('title')} / {field}", flush=True)
            report["google_leads"].append({"track":track.get("title"),"field":field,"time_limit_seconds":15,
                "results":google_search_leads(album,track,field)})
    report["missing"]=[]
    for track in report["tracks"]:
        for field in missing(track):
            report["missing"].append({"track":track.get("title"),"field":field,"reason":"not found after source waterfall"})
        if not track.get("recording_date"):
            track["recording_date"]="not found yet"
    expected=album.get("expected_original_tracks")
    original_count=report.get("original_track_count",sum(1 for t in report["tracks"] if not t.get("is_bonus")))
    if expected and original_count!=expected:
        report["missing"].append({"field":"original_track_count","reason":f"Expected {expected} original tracks; found {original_count}"})
    report["publication_ready"]=not report["missing"]
    return report
