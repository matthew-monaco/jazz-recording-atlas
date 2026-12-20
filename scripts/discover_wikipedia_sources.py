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
from urllib.parse import unquote, urlparse

import requests

API_URL_TEMPLATE = "https://{lang}.wikipedia.org/w/api.php"
USER_AGENT = "JazzRecordingAtlas/0.1 (Wikipedia reference discovery; https://github.com/matthew-monaco/jazz-recording-atlas)"
URL_RE = re.compile(r"https?://[^\s|<>\[\]{}]+", re.IGNORECASE)
REF_RE = re.compile(r"<ref\b([^>]*)>(.*?)</ref\s*>", re.IGNORECASE | re.DOTALL)
SELF_REF_RE = re.compile(r"<ref\b([^>]*)/\s*>", re.IGNORECASE | re.DOTALL)
HEADING_RE = re.compile(r"^[ \t]*(={2,6})[ \t]*(.*?)[ \t]*\1[ \t]*$", re.MULTILINE)
FIELD_RE = re.compile(r"\|\s*(url|title|work|publisher|website|date|author|access-date|page|pages|p|pp|volume|issue|chapter|edition|isbn|issn|doi)\s*=\s*([^|{}]+)", re.IGNORECASE)
RP_RE = re.compile(r"\{\{\s*rp\s*\|\s*([^|}]+)(?:\|[^}]*)?\}\}", re.IGNORECASE)

SOURCE_HOSTS = {
    "tom_lord_tjd": ("lordisco.com",),
    "brian_discography_site": ("jazzdiscography.com",),
    "discogs": ("discogs.com",),
    "musicbrainz": ("musicbrainz.org",),
    "allmusic": ("allmusic.com",),
    "jazzdisco": ("jazzdisco.org", "jazzdisco.com"),
    "archive": ("archive.org",),
    "worldcat": ("worldcat.org",),
    "google_books": ("books.google.",),
    "label_or_artist": ("bluenote.com", "ververecords.com", "impulserecords.com", "columbiajazz.com", "georgerussell.com"),
    "curated_album_review_dataset": ("vinylstandard.com",),
    "specialist_pressing_reference": ("londonjazzcollector.com",),
    "specialist_press": ("allaboutjazz.com", "jazzwise.com", "jazz.com", "tomhull.com"),
    "major_press": ("nytimes.com", "rollingstone.com", "npr.org", "washingtonpost.com", "ew.com"),
    "periodical_archive": ("worldradiohistory.com",),
    "chart_and_trade": ("billboard.com", "officialcharts.com", "riaa.com", "bpi.co.uk", "ultratop.be", "fimi.it", "sverigetopplistan.se", "offiziellecharts.de"),
    "institutional_archive": ("loc.gov", "si.edu", "rutgers.edu"),
    "periodical_index": ("ripm.org",),
    "music_bibliography": ("rilm.org", "oxfordmusiconline.com", "oxfordreference.com"),
    "rights_registry": ("ascap.com", "bmi.com", "gema.de"),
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
    if host == "web.archive.org":
        return "web_archive_mirror"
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
    page_locators = [clean_wikitext(value) for value in RP_RE.findall(raw)]
    for key in ("page", "pages", "p", "pp"):
        if fields.get(key) and fields[key] not in page_locators:
            page_locators.append(fields[key])
    return {
        "citation_index": index,
        "ref_name": (re.search(r'\bname\s*=\s*["\']?([^\s"\']+)', attrs, re.I) or [None, None])[1],
        "raw_wikitext": raw.strip(),
        "display_text": clean_wikitext(raw),
        "urls": urls,
        "source_categories": sorted({classify_url(url) for url in urls}),
        "citation_fields": fields,
        "page_locators": page_locators,
    }


def extract_citations(wikitext: str) -> list[dict]:
    """Extract references in document order and attach their nearest section heading."""
    events = []
    for match in REF_RE.finditer(wikitext):
        events.append((match.start(), "body", match.group(1), match.group(2)))
    for match in SELF_REF_RE.finditer(wikitext):
        events.append((match.start(), "reuse", match.group(1), ""))
    events.sort(key=lambda item: item[0])

    headings = list(HEADING_RE.finditer(wikitext))
    heading_index = 0
    current_heading = None
    current_level = None
    citations = []
    for offset, kind, attrs, body in events:
        while heading_index < len(headings) and headings[heading_index].start() < offset:
            heading = headings[heading_index]
            current_level = len(heading.group(1))
            current_heading = clean_wikitext(heading.group(2))
            heading_index += 1

        if kind == "body":
            citation = parse_reference(body, attrs, len(citations) + 1)
        else:
            name_match = re.search(r'\bname\s*=\s*["\']?([^\s"\']+)', attrs, re.I)
            citation = {
                "citation_index": len(citations) + 1,
                "ref_name": name_match.group(1) if name_match else None,
                "raw_wikitext": "",
                "display_text": "",
                "urls": [],
                "source_categories": [],
                "citation_fields": {},
                "named_reference_reuse": bool(name_match),
            }
        citation["section_title"] = current_heading
        citation["section_level"] = current_level
        citations.append(citation)
    return citations



def parse_target(target: str, default_lang: str = "en") -> tuple[str, str]:
    """Accept a page title or a full language-specific Wikipedia article URL."""
    target = target.strip()
    if target.startswith(("https://", "http://")):
        parsed = urlparse(target)
        host = (parsed.hostname or "").lower()
        match = re.fullmatch(r"([a-z0-9-]+)\.wikipedia\.org", host)
        if not match:
            raise ValueError(f"Not a Wikipedia article URL: {target}")
        lang = match.group(1)
        if parsed.path.startswith("/wiki/"):
            title = unquote(parsed.path[len("/wiki/"):])
        elif parsed.path.endswith("/w/index.php"):
            title = unquote((parsed.query.split("title=", 1)[-1]).split("&", 1)[0])
        else:
            raise ValueError(f"Could not extract a Wikipedia article title from: {target}")
    else:
        lang = default_lang
        title = target
    title = title.replace("_", " ").strip()
    if not title:
        raise ValueError(f"Empty Wikipedia page title: {target}")
    return lang, title


def fetch_page(target: str, session: requests.Session, default_lang: str = "en") -> dict:
    lang, title = parse_target(target, default_lang)
    response = session.get(
        API_URL_TEMPLATE.format(lang=lang),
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
        raise RuntimeError(f"{lang}:{title}: {payload['error'].get('info', 'MediaWiki API error')}")
    parsed = payload["parse"]
    wikitext = parsed.get("wikitext") or ""
    citations = extract_citations(wikitext)
    all_urls = parsed.get("externallinks") or []
    cited_urls = {url for citation in citations for url in citation["urls"]}
    external_links = [
        {"url": url, "source_category": classify_url(url), "appears_in_ref": url in cited_urls}
        for url in all_urls
    ]
    source_page = f"https://{lang}.wikipedia.org/?curid={parsed.get('pageid')}" if parsed.get("pageid") else None
    return {
        "page_title": parsed.get("title", title),
        "language": lang,
        "page_id": parsed.get("pageid"),
        "revision_id": parsed.get("revid"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_page": source_page,
        "source_url": source_page,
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
    parser.add_argument("--lang", default="en", help="Default Wikipedia language for bare page titles (default: en)")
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
                record = fetch_page(title, session, args.lang)
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                output.flush()
                print(
                    f"{title}: {record['citation_count']} citations, "
                    f"{len(record['external_links'])} external links",
                    file=sys.stderr,
                )
            except (requests.RequestException, ValueError, RuntimeError, KeyError) as exc:
                error = {
                    "page_title": title,
                    "source_target": title,
                    "error": str(exc),
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                }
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
