#!/usr/bin/env python3
"""Collect structured jazz-album metadata from Wikipedia pages in one page fetch."""
from __future__ import annotations
import argparse, json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote
import mwparserfromhell
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "JazzRecordingAtlas/0.1 (album metadata research; https://github.com/matthew-monaco/jazz-recording-atlas)"
TRACK_FIELDS = ("title", "length", "writer", "writers", "composer", "lyricist", "lyrics", "music", "extra", "note", "arranger")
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
    title = unquote(title)
    # One query response returns page identity, revision identity/timestamp, and
    # the full wikitext needed for infobox, tracklist, and citation extraction.
    response = session.get(
        API_URL,
        params={
            "action": "query",
            "titles": title,
            "redirects": "1",
            "prop": "info|revisions",
            "inprop": "url",
            "rvprop": "ids|timestamp|content",
            "rvslots": "main",
            "format": "json",
            "formatversion": "2",
        },
        timeout=(15, 60),
    )
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(f"{title}: {payload['error'].get('info', 'MediaWiki API error')}")
    pages = payload.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        raise RuntimeError(f"{title}: Wikipedia page not found")
    page = pages[0]
    revisions = page.get("revisions") or []
    if revisions:
        revision = revisions[0]
        slot = (revision.get("slots") or {}).get("main") or {}
        wikitext = slot.get("content") or slot.get("*") or ""
    else:
        # Some article endpoints/revisions intermittently omit the revision
        # slot while the public article remains readable. Fall back to the
        # MediaWiki parse endpoint instead of recording a false source failure.
        parsed = session.get(API_URL, params={
            "action": "parse", "page": page.get("title", title),
            "prop": "wikitext|revid", "format": "json",
        }, timeout=(15, 60))
        parsed.raise_for_status()
        parse_payload = parsed.json().get("parse") or {}
        wiki_value = parse_payload.get("wikitext") or ""
        wikitext = wiki_value.get("*", "") if isinstance(wiki_value, dict) else wiki_value
        if not wikitext:
            raise RuntimeError(f"{title}: Wikipedia query and parse endpoints returned no readable wikitext")
        revision = {
            "revid": parse_payload.get("revid"),
            "timestamp": None,
            "slots": {"main": {"content": wikitext}},
        }
    code = mwparserfromhell.parse(wikitext)
    album, tracks, templates = {}, [], []
    tracklist_index = 0
    for template_index, template in enumerate(code.filter_templates(recursive=True), start=1):
        name = re.sub(r"\s+", " ", str(template.name).strip().casefold())
        values = template_values(template)
        if name in ALBUM_TEMPLATE_NAMES:
            for field in ALBUM_FIELDS:
                if values.get(field):
                    album[field] = values[field]
            templates.append({
                "template_index": template_index,
                "template": name,
                "fields": sorted(values),
            })
        elif name in TRACK_TEMPLATE_NAMES:
            tracklist_index += 1
            templates.append({
                "template_index": template_index,
                "tracklist_index": tracklist_index,
                "template": name,
                "fields": sorted(values),
            })
            numbers = sorted({
                int(match.group(1))
                for key in values
                if (match := re.fullmatch(
                    r"(?:title|length|writer|writers|composer|lyricist|lyrics|music|extra|note|arranger)(\d+)",
                    key,
                ))
            })
            for number in numbers:
                track = {
                    "track_number": number,
                    "tracklist_index": tracklist_index,
                    "tracklist_template": name,
                    "template_index": template_index,
                }
                for field in TRACK_FIELDS:
                    if values.get(f"{field}{number}"):
                        track[field] = values[f"{field}{number}"]
                if track.get("title"):
                    tracks.append(track)
    page_url = page.get("canonicalurl") or (
        f"https://en.wikipedia.org/?curid={page.get('pageid')}"
        if page.get("pageid")
        else f"https://en.wikipedia.org/wiki/{page['title'].replace(' ', '_')}"
    )
    return {
        "page_title": page.get("title", title),
        "page_id": page.get("pageid"),
        "revision_id": revision.get("revid"),
        "revision_timestamp": revision.get("timestamp"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_url": page_url,
        "source_license": "CC BY-SA 4.0",
        "source_attribution": f"Wikipedia contributors, {page.get('title', title)}, revision {revision.get('revid')}; CC BY-SA 4.0.",
        "album_fields": album,
        "tracks": tracks,
        "section_citations": citations_by_section(wikitext),
        "templates": templates,
        "extraction_notes": [
            "Wikipedia page facts are secondary-source candidate evidence.",
            "Track listing fields retain release/article scope and must be matched to a specific release.",
            "Tracklist index and template locator distinguish multiple tracklists on one page.",
            "Album-wide personnel is not assumed to apply to every track.",
            "Recording date and release date are stored separately.",
            "Track writer/lyricist values are not automatically promoted to canonical work credits.",
        ],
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
