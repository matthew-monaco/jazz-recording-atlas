#!/usr/bin/env python3
"""Collect structured jazz-album metadata from Wikipedia pages in one page fetch."""
from __future__ import annotations
import argparse, json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import mwparserfromhell
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "JazzRecordingAtlas/0.1 (album metadata research; https://github.com/matthew-monaco/jazz-recording-atlas)"
TRACK_FIELDS = ("title", "length", "writer", "lyrics", "music", "extra", "note", "arranger")
ALBUM_FIELDS = ("name", "artist", "released", "recorded", "studio", "venue", "genre", "length", "label", "producer", "recorded_by", "chronology")
TRACK_TEMPLATE_NAMES = {"track listing", "tracklist", "track listing start"}
ALBUM_TEMPLATE_NAMES = {"infobox album", "infobox musical album"}

def clean(value: Any) -> str | None:
    if value is None: return None
    text = mwparserfromhell.parse(str(value)).strip_code().strip()
    text = re.sub(r"\s+", " ", text)
    return text or None

def template_values(template: Any) -> dict[str, str]:
    values = {}
    for param in template.params:
        key = str(param.name).strip().casefold().replace("_", " ")
        value = clean(param.value)
        if value: values[key] = value
    return values

def citations_by_section(wikitext: str) -> dict[str, list[str]]:
    from scripts.discover_wikipedia_sources import extract_citations
    grouped: dict[str, list[str]] = {}
    for item in extract_citations(wikitext):
        section = item.get("section_title") or "Lead"
        labels = ([item.get("display_text")] if item.get("display_text") else []) + (item.get("urls") or [])
        if labels: grouped.setdefault(section, []).extend(labels)
    return {key: list(dict.fromkeys(value)) for key, value in grouped.items()}

def extract_page(title: str, session: requests.Session) -> dict:
    response = session.get(API_URL, params={"action":"parse","page":title,"prop":"wikitext|sections","format":"json","formatversion":"2"}, timeout=(15,60))
    response.raise_for_status()
    payload = response.json()
    if "error" in payload: raise RuntimeError(f"{title}: {payload['error'].get('info','MediaWiki API error')}")
    parsed = payload["parse"]
    wikitext = parsed.get("wikitext") or ""
    code = mwparserfromhell.parse(wikitext)
    album, tracks, templates = {}, [], []
    for template in code.filter_templates(recursive=True):
        name = re.sub(r"\s+", " ", str(template.name).strip().casefold())
        values = template_values(template)
        if name in ALBUM_TEMPLATE_NAMES:
            for field in ALBUM_FIELDS:
                if values.get(field): album[field] = values[field]
            templates.append({"template":name,"fields":sorted(values)})
        elif name in TRACK_TEMPLATE_NAMES:
            templates.append({"template":name,"fields":sorted(values)})
            numbers = sorted({int(m.group(1)) for key in values if (m := re.fullmatch(r"(?:title|length|writer|lyrics|music|extra|note|arranger)(\d+)",key))})
            for number in numbers:
                track = {"track_number":number}
                for field in TRACK_FIELDS:
                    if values.get(f"{field}{number}"): track[field] = values[f"{field}{number}"]
                if track.get("title"): tracks.append(track)
    return {
        "page_title":parsed.get("title",title),"page_id":parsed.get("pageid"),"revision_id":parsed.get("revid"),
        "retrieved_at":datetime.now(timezone.utc).isoformat(),
        "source_url":f"https://en.wikipedia.org/?curid={parsed.get('pageid')}" if parsed.get("pageid") else f"https://en.wikipedia.org/wiki/{title.replace(' ','_')}",
        "album_fields":album,"tracks":tracks,"section_citations":citations_by_section(wikitext),"templates":templates,
        "extraction_notes":[
            "Wikipedia page facts are secondary-source candidate evidence.",
            "Track listing fields retain release/article scope and must be matched to a specific release.",
            "Album-wide personnel is not assumed to apply to every track.",
            "Recording date and release date are stored separately.",
            "Track writer/lyricist values are not automatically promoted to canonical work credits."
        ]
    }

def main() -> None:
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",default="data/wikipedia-album-seeds.txt")
    parser.add_argument("--output",default="artifacts/wikipedia-album-metadata.jsonl")
    parser.add_argument("--delay",type=float,default=1.0)
    args=parser.parse_args()
    session=requests.Session(); session.headers.update({"User-Agent":USER_AGENT})
    titles=[line.strip() for line in Path(args.input).read_text(encoding="utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    output=Path(args.output); output.parent.mkdir(parents=True,exist_ok=True); succeeded=0
    with output.open("w",encoding="utf-8") as handle:
        for index,title in enumerate(titles):
            try:
                record=extract_page(title,session); succeeded+=1
                print(f"OK {title}: {len(record['tracks'])} track rows, {len(record['album_fields'])} album fields")
            except (requests.RequestException,RuntimeError,ValueError,KeyError) as exc:
                record={"page_title":title,"retrieved_at":datetime.now(timezone.utc).isoformat(),"error_type":type(exc).__name__,"error":str(exc)}
                print(f"ERROR {title}: {exc}")
            handle.write(json.dumps(record,ensure_ascii=False)+"\n")
            if index+1<len(titles): time.sleep(max(0.0,args.delay))
    print(f"Collected structured metadata from {succeeded}/{len(titles)} Wikipedia pages.")

if __name__=="__main__": main()
