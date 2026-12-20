#!/usr/bin/env python3
"""Discover album articles from an artist's Wikipedia discography and extract structured evidence.

The command is deliberately artist-scoped: it resolves a discography page (or falls
back to discography sections on the artist page), follows only links in those
sections, and retains pages that expose album/track-list templates. It writes the
same JSONL contract consumed by ingest_wikipedia_album_metadata.py.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import mwparserfromhell
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.collect_wikipedia_album_metadata import API_URL, USER_AGENT, extract_page

DISCOGRAPHY_SECTION = re.compile(r"discograph|album|recording|studio album|solo album", re.I)
NON_ALBUM_LINKS = re.compile(r"^(?:discography|bibliography|filmography|list of|category:|file:|template:|special:)", re.I)


def api_json(session: requests.Session, params: dict) -> dict:
    response = session.get(API_URL, params={**params, "format": "json", "formatversion": "2"}, timeout=(15, 60))
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("info", "MediaWiki API error"))
    return payload


def search_discography_page(artist: str, session: requests.Session) -> str | None:
    queries = [f'intitle:"{artist} discography"', f'"{artist}" discography']
    for query in queries:
        payload = api_json(session, {"action": "query", "list": "search", "srsearch": query, "srnamespace": 0, "srlimit": 10})
        hits = payload.get("query", {}).get("search", [])
        for hit in hits:
            title = hit.get("title", "")
            if "discograph" in title.casefold():
                return title
    return None


def section_links(wikitext: str, allow_unheaded_discography: bool = False) -> list[str]:
    """Extract unique main-namespace links from discography/albums sections only."""
    code = mwparserfromhell.parse(wikitext)
    sections = re.split(r"(?m)^[ \t]*(={2,6})[ \t]*(.*?)\s*\1[ \t]*$", wikitext)
    selected_text = []
    if len(sections) >= 4:
        for index in range(1, len(sections), 3):
            heading = sections[index + 1] if index + 1 < len(sections) else ""
            body = sections[index + 2] if index + 2 < len(sections) else ""
            if DISCOGRAPHY_SECTION.search(heading):
                selected_text.append(body)
    if not selected_text and allow_unheaded_discography:
        # Dedicated discography pages sometimes put all albums in one lead table.
        selected_text = [wikitext]
    elif not selected_text:
        # Artist articles may mention discography in prose without a matching section.
        if "discograph" in code.strip_code().casefold():
            selected_text = [wikitext]
    titles = []
    for text in selected_text:
        for link in mwparserfromhell.parse(text).filter_wikilinks(recursive=True):
            title = str(link.title).split("#", 1)[0].strip().replace("_", " ")
            if not title or ":" in title or NON_ALBUM_LINKS.match(title):
                continue
            if title not in titles:
                titles.append(title)
    return titles


def fetch_wikitext(title: str, session: requests.Session) -> str:
    payload = api_json(session, {"action": "parse", "page": title, "prop": "wikitext"})
    return payload.get("parse", {}).get("wikitext") or ""


def discover_artist(artist: str, session: requests.Session, max_albums: int, delay: float) -> tuple[str | None, list[dict]]:
    discography = search_discography_page(artist, session)
    source_page = discography
    if not source_page:
        # Exact artist page fallback; links are still restricted to discography-like sections.
        payload = api_json(session, {"action": "query", "list": "search", "srsearch": f'"{artist}"', "srnamespace": 0, "srlimit": 10})
        hits = payload.get("query", {}).get("search", [])
        source_page = next((hit["title"] for hit in hits if hit.get("title", "").casefold() == artist.casefold()), None)
    if not source_page:
        raise RuntimeError(f"No Wikipedia artist or discography page found for {artist!r}")
    links = section_links(fetch_wikitext(source_page, session), allow_unheaded_discography="discograph" in source_page.casefold())[:max_albums]
    records = []
    for index, title in enumerate(links):
        try:
            record = extract_page(title, session)
            templates = {item.get("template") for item in record.get("templates", [])}
            if not record.get("album_fields") and not ({"track listing", "tracklist", "track listing start"} & templates):
                continue
            record["discovery"] = {
                "requested_artist": artist,
                "discography_page": source_page,
                "discovery_method": "discography_page" if "discograph" in source_page.casefold() else "artist_page_section",
                "discovered_at": datetime.now(timezone.utc).isoformat(),
            }
            records.append(record)
            print(f"OK {artist}: {title} ({len(record.get('tracks', []))} track rows)")
        except (requests.RequestException, RuntimeError, ValueError, KeyError) as exc:
            print(f"WARN {artist}: {title}: {exc}", file=sys.stderr)
        if index + 1 < len(links):
            time.sleep(max(1.0, delay))
    return source_page, records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artist", required=True, help="Artist name, e.g. 'Earl Hines'")
    parser.add_argument("--output", default="artifacts/wikipedia-targeted-albums.jsonl")
    parser.add_argument("--max-albums", type=int, default=100)
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args()
    if args.max_albums < 1:
        parser.error("--max-albums must be positive")
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    source_page, records = discover_artist(args.artist, session, args.max_albums, args.delay)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Discovered {len(records)} album pages for {args.artist} via {source_page or 'no page'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
