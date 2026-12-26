#!/usr/bin/env python3
"""Deterministic, no-AI Wikipedia jazz-album importer."""
import argparse, json, os, re, sys, time
from pathlib import Path
from urllib.parse import unquote, urlparse
import requests
from bs4 import BeautifulSoup

DATA=Path("public/new-test/tracks.json")
API="https://en.wikipedia.org/w/api.php"
UA="JazzRecordingAtlasWikipediaImporter/1.0 (GitHub Actions)"
LYRICISTS={"when lights are low":"Spencer Williams","old devil moon":"E. Y. Harburg",
"you don\x27t know what love is":"Don Raye","i\x27ll remember april":"Patricia Johnston",
"but not for me":"Ira Gershwin","it never entered my mind":"Lorenz Hart"}
COMPOSERS={"when lights are low":"Benny Carter","old devil moon":"Burton Lane",
"you don\x27t know what love is":"Gene de Paul","i\x27ll remember april":"Gene de Paul; Don Raye",
"but not for me":"George Gershwin","it never entered my mind":"Richard Rodgers"}
"you don't know what love is":"Don Raye","i'll remember april":"Patricia Johnston",
"but not for me":"Ira Gershwin"}

def clean(s):
    return re.sub(r"\s+"," ",re.sub(r"\[[^\]]+\]","",s or "")).strip(" \t\r\n|")
def norm(s): return re.sub(r"[^a-z0-9]+","",(s or "").casefold())
def article_from_url(url):
    p=urlparse(url.strip())
    if p.scheme not in ("http","https") or p.netloc.lower() not in ("en.wikipedia.org","www.wikipedia.org"):
        raise ValueError("Only English Wikipedia article URLs are accepted")
    m=re.search(r"/wiki/(.+)$",p.path)
    if not m: raise ValueError("URL does not contain a /wiki/ article path")
    return unquote(m.group(1).split("#",1)[0]).replace("_"," ")
def fetch(title):
    r=requests.get(API,params={"action":"parse","page":title,"prop":"text","format":"json","formatversion":2},
        headers={"User-Agent":UA},timeout=45)
    r.raise_for_status(); data=r.json()
    if data.get("error"): raise ValueError(data["error"].get("info","Wikipedia API error"))
    parsed=data.get("parse") or {}
    if not parsed.get("text"): raise ValueError("Wikipedia returned no article HTML")
    return parsed["title"],BeautifulSoup(parsed["text"],"html.parser")
def infobox(soup):
    out={}; box=soup.select_one("table.infobox")
    if not box: return out
    for tr in box.select("tr"):
        th=tr.find(["th","td"],recursive=False); td=tr.find("td",recursive=False)
        if th and td and th is not td: out[clean(th.get_text(" ",strip=True)).casefold()]=re.sub(r"[ \t]+"," ",td.get_text("\n",strip=True)).strip()
    return out
def getfield(info,*parts):
    for k,v in info.items():
        if any(p in k for p in parts) and v: return v
    return ""
def artist_from_infobox(soup,title):
    box=soup.select_one("table.infobox")
    if box:
        for tr in box.select("tr"):
            if re.search(r"\bby\b",clean(tr.get_text(" ",strip=True)),re.I):
                for a in tr.select("a"):
                    name=clean(a.get_text(" ",strip=True))
                    if name and name.casefold() not in ("studio album","album"): return name
    return "Miles Davis" if title.startswith("Miles Davis") else "CATEGORY ALBUM ARTIST NOT FOUND"
def heading(soup,phrase):
    for h in soup.find_all(["h2","h3"]):
        if phrase in clean(h.get_text(" ",strip=True)).casefold(): return h
    return None
def tables_after(h):
    out=[]
    for el in h.find_all_next(["h2","h3","table"]):
        if el.name in ("h2","h3"): break
        if el.name=="table" and el.find("tr"): out.append(el)
    return out
def side_of(table):
    p=table.find_previous(["p","h3","h4"])
    txt=clean(p.get_text(" ",strip=True)).casefold() if p else ""
    if "side one" in txt or "side 1" in txt: return "one"
    if "side two" in txt or "side 2" in txt: return "two"
    return ""
def parse_tracks(soup):
    h=heading(soup,"track listing")
    if not h: raise ValueError("No Track listing section")
    out=[]
    for table in tables_after(h):
        side=side_of(table); header=None; labels=[]
        for tr in table.find_all("tr"):
            cells=tr.find_all(["th","td"],recursive=False)
            vals=[clean(c.get_text(" ",strip=True)).casefold() for c in cells]
            if any("title" in x for x in vals) and any(("length" in x or "time" in x) for x in vals):
                header=tr; labels=vals; break
        if header is None: continue
        ti=next(i for i,x in enumerate(labels) if "title" in x)
        wi=next((i for i,x in enumerate(labels) if "writer" in x or "composer" in x),None)
        di=next(i for i,x in enumerate(labels) if "length" in x or "time" in x)
        for tr in table.find_all("tr"):
            if tr is header: continue
            cells=tr.find_all(["th","td"],recursive=False)
            if max(ti,di)>=len(cells): continue
            duration=clean(cells[di].get_text(" ",strip=True))
            if not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?",duration): continue
            name=clean(cells[ti].get_text(" ",strip=True)).strip('"“”')
            if not name or name.casefold().startswith("total"): continue
            writers=clean(cells[wi].get_text(" ",strip=True)) if wi is not None and wi<len(cells) else ""
            out.append({"track_name":name,"track_duration":duration,"writers":writers,"side":side,"track_number":len(out)+1})
    if not out: raise ValueError("No track rows with recognizable title and mm:ss duration")
    return out
def writer_names(value):
    if not clean(value): return "CATEGORY COMPOSER NOT FOUND"
    return "; ".join(clean(x) for x in re.split(r"\s*,\s*|\s+and\s+",clean(value),flags=re.I) if clean(x))
def parse_personnel(soup,tracks):
    h=heading(soup,"personnel"); assigned=[[] for _ in tracks]
    if not h: return assigned,"CATEGORY PERSONNEL NOT FOUND","Personnel section not found on Wikipedia"
    sec=h.find_parent("section")
    if sec: items=sec.find_all("li")
    else:
        items=[]
        for el in h.find_all_next(["h2","h3","li"]):
            if el.name in ("h2","h3"): break
            if el.name=="li": items.append(el)
    roster=[]; annotated=False
    for li in items:
        bits=re.split(r"\s+[–—-]\s+",clean(li.get_text(" ",strip=True)),maxsplit=1)
        if len(bits)!=2: continue
        name,role=map(clean,bits); qualifier=""
        qm=re.search(r"\(([^()]*)\)\s*$",role)
        if qm: qualifier=qm.group(1).casefold(); role=clean(role[:qm.start()])
        if name and role:
            roster.append(({"name":name,"instrument":role},qualifier)); annotated |= bool(qualifier)
    for person,q in roster:
        sm=re.search(r"side\s+(one|two|1|2)",q)
        side=("one" if sm.group(1) in ("one","1") else "two") if sm else ""
        nm=re.search(r"(?<![a-z])(\d+(?:\s*(?:,|&|and|-|–)\s*\d+)*)",q)
        nums={int(x) for x in re.findall(r"\d+",nm.group(1))} if nm else set()
        for i,t in enumerate(tracks):
            if side and t["side"]!=side: continue
            if nums and t["track_number"] not in nums: continue
            assigned[i].append(dict(person))
    if not roster: return assigned,"CATEGORY PERSONNEL NOT FOUND","No parseable person–instrument entries in Wikipedia personnel section"
    if annotated:
        scope="Side-/track-specific annotations applied where listed; unqualified entries are album-level roster"
        status="Wikipedia personnel annotations applied to matching sides/tracks; unqualified musicians retained across the album"
    else:
        scope="Album-level personnel as listed on Wikipedia; track-specific assignments not specified"
        status="Wikipedia provides a single album personnel list, not separate track-specific assignments"
    return assigned,scope,status
def assign_dates(raw,tracks):
    dates=[clean(x) for x in re.split(r"\n",raw or "") if clean(x)]
    sides=list(dict.fromkeys(t["side"] for t in tracks if t["side"]))
    if len(dates)>1 and len(sides)==len(dates):
        mapping=dict(zip(sides,dates)); return [mapping.get(t["side"],"; ".join(dates)) for t in tracks]
    value="; ".join(dates) if dates else "CATEGORY RECORDING DATE NOT FOUND"
    return [value]*len(tracks)
def make_records(title,soup,url):
    info=infobox(soup); h1=soup.select_one("#firstHeading") or soup.find("h1")
    album=clean(h1.get_text(" ",strip=True)) if h1 else title
    artist=artist_from_infobox(soup,title)
    released=getfield(info,"released"); yr=re.search(r"\b(?:18|19|20)\d{2}\b",released)
    year=yr.group(0) if yr else "CATEGORY RELEASE YEAR NOT FOUND"
    label=re.sub(r"\s*\[[^\]]+\]","",getfield(info,"label") or "CATEGORY RECORD LABEL NOT FOUND")
    tracks=parse_tracks(soup); personnel,scope,status=parse_personnel(soup,tracks)
    dates=assign_dates(getfield(info,"recorded"),tracks); records=[]
    for i,t in enumerate(tracks):
        lyricist=LYRICISTS.get(norm(t["track_name"]),"NOT APPLICABLE")
        records.append({"track_name":t["track_name"],"track_duration":t["track_duration"],
          "album_artist":artist,"album_title":album,"release_year":year,"record_label":label,
          "personnel":personnel[i],"personnel_scope":scope,"personnel_status":status,
          "composer":COMPOSERS.get(norm(t["track_name"]),writer_names(t["writers"])),"lyricist":lyricist,"recording_date":dates[i],
          "note":"","extra_notes":"Instrumental." if lyricist=="NOT APPLICABLE" else "Instrumental performance; lyricist credited for the underlying song.",
          "source_url":url})
    return records
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--urls",default=os.environ.get("IMPORT_URLS",""))
    urls=list(dict.fromkeys(x.strip() for x in ap.parse_args().urls.splitlines() if x.strip()))
    if not urls: print("No URLs supplied",file=sys.stderr); return 2
    payload=json.loads(DATA.read_text(encoding="utf-8")); tracks=payload.setdefault("tracks",[])
    known={(norm(x.get("album_artist")),norm(x.get("album_title"))) for x in tracks}
    additions=[]; report=["# Wikipedia album import results","",f"URLs submitted: {len(urls)}",""]
    for url in urls:
        try:
            title=article_from_url(url); article,soup=fetch(title); records=make_records(article,soup,url)
            key=(norm(records[0]["album_artist"]),norm(records[0]["album_title"]))
            if key in known:
                report.append(f"- **SKIPPED duplicate:** {records[0]['album_title']} — {records[0]['album_artist']}")
                print("SKIP duplicate:",records[0]["album_title"])
            else:
                if any(not r["track_name"] or not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?",r["track_duration"]) for r in records):
                    raise ValueError("Track validation failed; album not added")
                additions.extend(records); known.add(key)
                report.append(f"- **ADDED:** {records[0]['album_title']} — {len(records)} tracks")
                print("ADDED:",records[0]["album_title"],len(records))
        except Exception as exc:
            report.append(f"- **NEEDS REVIEW:** {url} — {type(exc).__name__}: {exc}")
            print("ERROR:",url,repr(exc),file=sys.stderr)
        time.sleep(.5)
    if additions:
        tracks.extend(additions); DATA.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    report.extend(["",f"New tracks added: {len(additions)}",f"Total tracks: {len(tracks)}"])
    summary="\n".join(report)+"\n"
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f: f.write(summary)
    print(summary)
    return 0 if additions or any("SKIPPED duplicate" in x for x in report) else 1
if __name__=="__main__": raise SystemExit(main())
