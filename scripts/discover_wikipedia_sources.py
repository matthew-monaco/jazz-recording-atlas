#!/usr/bin/env python3
"""Discover source leads cited by Wikipedia album pages via the MediaWiki API.

This is a research queue generator, not a metadata importer. It preserves page
revision and citation context so humans can evaluate the original sources before
any field-level assertions are created.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

import requests

API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "JazzRecordingAtlas/0.1 (Wikipedia reference discovery; https://github.com/matthew-monaco/jazz-recording-atlas)"
URL_RE = re.compile(r"https?://[^\s|<>\[\]{}]+", re.IGNORECASE)
REF_RE = re.compile(r"<ref\b([^>]*)>(.*?)</ref\s*>", re.IGNORECASE | re.DOTALL)
SELF_REF_RE = re.compile(r"<ref\b([^>]*)/\s*>", re.IGNORECASE | re.DOTALL)
FIELD_RE = re.compile(r"\|\s*(url|title|work|publisher|website|date|author|access-date)\s*=\s*([^|{}]+)", re.IGNORECASE)

SOURCE_HOSTS = {
    "tom_lord_tjd": ("lordisco.com",),
    "jazz_discography_project": ("jazzdiscography.com",),
    "discogs": ("discogs.com",),
    "musicbrainz": ("musicbrainz.org",),
    "allmusic": ("allmusic.com",),
    "jazzdisco": ("jazzdisco.org", "jazzdisco.com"),
    "archive": ("archive.org",),
    "worldcat": ("worldcat.org",),
    "google_books": ("books.google.",),
    "label_or_artist": ("bluenote.com", "ververecords.com", "impulserecords.com"),
}


def clean_wikitext(value: str) -> str:
    value = re.sub(r"<!--.*?-->", " ", value, flags=re.DOTALL)
    value = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]+)\]\]", r"\1", value)
    value = re.sub(r"\[https?://[^ ]+\s+([^\]]+)\]", r"\1", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"'{2,}", "", value)
    return " ".join(html.unescape(value).split())


def classify_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for category, hosts in SOURCE_HOSTS.items():
        if any(host == item or host.endswith("." + item) or item in host for item in hosts):
            return category
    if any(token in host for token in ("label", "records", "music", "jazz")):
        return "specialist_or_industry_source"
    return "unclassified"


def urls_in(text: str) -> list[str]:
    found = []
    for match in URL_RE.findall(text):
        url = match.rstrip(".,;:)\"'")
        if url not in found:
            found.append(url)
    return found


def parse_reference(raw: str, attrs: str, index: int) -> dict:
    urls = urls_in(raw)
    fields = {key.lower(): clean_wikitext(value) for key, value in FIELD_RE.findall(raw)}
    return {
        "citation_index": index,
        "ref_name": (re.search(r'\bname\s*=\s*["\']?([^\s"\']+)', attrs, re.I) or [None, None])[1],
        "raw_wikitext": raw.strip(),
        "display_text": clean_wikitext(raw),
        "urls": urls,
        "source_categories": sorted({classify_url(url) for url in urls}),
        "citation_fields": fields,
    }


def extract_citations(wikitext: str) -> list[dict]:
    citations = []
    for attrs, body in REF_RE.findall(wikitext):
        citations.append(parse_reference(body, attrs, len(citations) + 1))
    for attrs in SELF_REF_RE.findall(wikitext):
        name_match = re.search(r'\bname\s*=\s*["\']?([^\s"\']+)', attrs, re.I)
        if name_match:
            citations.append({
                "citation_index": len(citations) + 1,
                "ref_name": name_match.group(1),
                "raw_wikitext": "",
                "display_text": "",
                "urls": [],
                "source_categories": [],
                "citation_fields": {},
                "named_reference_reuse": True,
            })
    return citations


def fetch_page(title: str, session: requests.Session) -> dict:
    response = session.get(
        API_URL,
        params={
            "action": "parse",
            "page": title,
            "prop": "wikitext|externallinks|sections",
            "format": "json",
            "formatversion": "2",
        },
        timeout=(15, 60),
    )
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(f"{title}: {payload['error'].get('info', 'MediaWiki API error')}")
    parsed = payload["parse"]
    wikitext = parsed.get("wikitext") or ""
    citations = extract_citations(wikitext)
    all_urls = parsed.get("externallinks") or []
    cited_urls = {url for citation in citations for url in citation["urls"]}
    external_links = [
        {"url": url, "source_category": classify_url(url), "appears_in_ref": url in cited_urls}
        for url in all_urls
    ]
    return {
        "page_title": parsed.get("title", title),
        "page_id": parsed.get("pageid"),
        "revision_id": parsed.get("revid"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_page": f"https://en.wikipedia.org/?curid={parsed.get('pageid')}" if parsed.get("pageid") else None,
        "sections": [
            {"index": section.get("index"), "line": section.get("line"), "anchor": section.get("anchor")}
            for section in parsed.get("sections", [])
        ],
        "citation_count": len(citations),
        "citations": citations,
        "external_links": external_links,
        "research_notes": [
            "Wikipedia is a discovery source here, not an automatically trusted authority.",
            "Follow cited URLs to original sources and record the field, track/session scope, and exact locator.",
            "Album-wide personnel must not be copied to individual tracks without track/session-specific evidence.",
        ],
    }


def iter_titles(args: argparse.Namespace) -> Iterable[str]:
    for title in args.titles:
        if title.strip():
            yield title.strip()
    if args.input:
        for line in Path(args.input).read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                yield line.strip()
    if not args.titles and not args.input:
        for line in sys.stdin:
            if line.strip() and not line.lstrip().startswith("#"):
                yield line.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("titles", nargs="*", help="Wikipedia page titles (spaces are fine when quoted)")
    parser.add_argument("--input", help="UTF-8 file containing one Wikipedia title per line")
    parser.add_argument("--output", default="-", help="JSONL output path (default: stdout)")
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds between API requests (default: 1)")
    args = parser.parse_args()

    titles = list(dict.fromkeys(iter_titles(args)))
    if not titles:
        parser.error("provide page titles, --input, or titles on stdin")

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    output = open(args.output, "w", encoding="utf-8") if args.output != "-" else sys.stdout
    try:
        for index, title in enumerate(titles):
            try:
                record = fetch_page(title, session)
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                output.flush()
                print(f"{title}: {record['citation_count']} citations, {len(record['external_links'])} external links", file=sys.stderr)
            except (requests.RequestException, ValueError, RuntimeError, KeyError) as exc:
                error = {"page_title": title, "error": str(exc), "retrieved_at": datetime.now(timezone.utc).isoformat()}
                output.write(json.dumps(error, ensure_ascii=False) + "\n")
                output.flush()
                print(f"{title}: ERROR: {exc}", file=sys.stderr)
            if index + 1 < len(titles):
                time.sleep(max(0.0, args.delay))
    finally:
        if output is not sys.stdout:
            output.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
