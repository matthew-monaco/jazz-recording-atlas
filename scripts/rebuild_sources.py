"""Secondary-source fallback adapters for the clean album research pipeline."""
from __future__ import annotations
import os, re, time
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

def google_search_leads(album,track,field):
    key,cx=os.getenv("GOOGLE_CSE_API_KEY"),os.getenv("GOOGLE_CSE_CX")
    if not key or not cx: return []
    query=f'"{track["title"]}" "{album["title"]}" jazz {field}'
    started=time.monotonic()
    try:
        r=requests.get("https://www.googleapis.com/customsearch/v1",
            params={"key":key,"cx":cx,"q":query,"num":5},headers={"User-Agent":UA},timeout=60)
        r.raise_for_status()
        if time.monotonic()-started>60: return []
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
    report["google_leads"]=[]
    if not os.getenv("GOOGLE_CSE_API_KEY") or not os.getenv("GOOGLE_CSE_CX"):
        report["attempts"].append({"source":"Google Custom Search","field":"last-resort missing fields","outcome":"not configured","note":"Set GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX to enable one 60-second query per missing field."})
    for track in report["tracks"]:
        for field in missing(track):
            report["google_leads"].append({"track":track.get("title"),"field":field,"time_limit_seconds":60,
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
