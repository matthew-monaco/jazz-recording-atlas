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
HEADING_RE = re.compile(r"^[ \t]*(={2,6})[ \t]*(.*?)[ \t]*\1[ \t]*$", re.MULTILINE)
FIELD_RE = re.compile(r"\|\s*(url|title|work|publisher|website|date|author|access-date)\s*=\s*([^|{}]+)", re.IGNORECASE)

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

