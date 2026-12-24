#!/usr/bin/env python3
"""Research one jazz album as an isolated, provenance-preserving transaction.

This first implementation establishes the clean pipeline contract and MusicBrainz
first pass. Secondary-source adapters are intentionally explicit and never
silently promote album-level credits to track-level personnel.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
from html.parser import HTMLParser
import unicodedata
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
MB_API = "https://musicbrainz.org/ws/2"
UA = "JazzRecordingAtlas/1.0 (https://github.com/matthew-monaco/jazz-recording-atlas)"
TAKE_RE = re.compile(r"\s*[\(\[]\s*(?:take|tk\.?|alternate take|alt\.? take)\s*#?\s*\d+[a-z]?(?:\s*/\s*(?:alternate|breakdown(?:\s+with\s+studio\s+dialogue)?|false\s+start))?\s*[\)\]]\s*$", re.I)
VARIANT_RE = re.compile(r"\s*(?:[,–—-]|\(|\[)\s*(piano intro|intro|take\s*#?\s*\d+[a-z]?|alternate(?:\s+take)?(?:\s*#?\s*\d+[a-z]?)?|alternative(?:\s+take)?(?:\s*#?\s*\d+[a-z]?)?|alt\.?(?:\s+take)?(?:\s*#?\s*\d+[a-z]?)?|alternate version|vocal overdub\s*\d+|undubbed version|breakdown(?:\s+with\s+studio\s+dialogue)?|false start|studio sequence(?:\s+\d+)?|live(?:\s+(?:at|in)\s+[^)\]]+|\s+version)?|outtake)\s*(?:\)|\])?\s*$", re.I)
SPOTIFY_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")
SPOTIFY_MAX_INLINE_RETRY_AFTER_SECONDS = 120


class SpotifyRateLimitError(RuntimeError):
    """A Spotify 429 that must be deferred rather than retried immediately."""
    def __init__(self, response: requests.Response, reason: str | None, retry_after: float):
        self.response = response
        self.reason = reason
        self.retry_after = retry_after
        super().__init__(
            f"Spotify HTTP 429; reason={reason or 'unspecified'}; "
            f"retry_after={retry_after:g}s; response={spotify_error_payload(response)}"
        )


def spotify_error_payload(response: requests.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except (ValueError, requests.exceptions.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def spotify_rate_limit_reason(response: requests.Response) -> str | None:
    payload = spotify_error_payload(response)
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    reason = error.get("reason")
    return str(reason) if reason else None
REQUIRED_METADATA = ("title", "artist", "primary_release_title", "earliest_release_year", "composer", "duration_ms", "personnel")
REQUIRED = REQUIRED_METADATA

SPOTIFY_IDENTITY_FIELDS = {"title", "artist", "duration_ms"}
UNATTRIBUTED_VARIANTS = {"alternate take", "undubbed version", "breakdown", "false start"}

def spotify_matching_metadata_gaps(missing):
    """Only fields required to identify a Spotify recording can block Spotify lookup."""
    return [item for item in (missing or []) if item.get("field") in SPOTIFY_IDENTITY_FIELDS]

def personnel_is_explicitly_uncredited(track):
    variant=str(track.get("variant") or "").casefold()
    is_variant=(variant in UNATTRIBUTED_VARIANTS or variant.startswith("take ")
                or variant.startswith("vocal overdub"))
    return bool(track.get("is_bonus") and is_variant
                and track.get("personnel_status")=="not_separately_credited")



def norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def strip_production_suffixes(title: str) -> str:
    """Remove mastering/edition labels without removing performance identity."""
    raw = str(title or "").strip()
    suffix_patterns = (
        r"\s*[-–—]\s*remaster(?:ed)?\s*\d{4}\s*/\s*rudy van gelder edition\s*$",
        r"\s*/\s*remaster(?:ed)?\s*\d{4}\s*/\s*rudy van gelder edition\s*$",
        r"\s*[-–—]\s*rudy van gelder edition\s*/\s*remaster(?:ed)?\s*\d{4}\s*$",
        r"\s*[-–—]\s*rudy van gelder edition(?:\s*/\s*remaster(?:ed)?(?:\s*\d{4})?)?\s*$",
        r"\s*[-–—]\s*rudy van gelder remaster(?:ed)?(?:\s+\d{4})?\s*$",
        r"\s*(?:[-–—:]\s*)?(?:\(|\[)?\s*(?:\d{4}\s+)?(?:digital\s+)?remaster(?:ed)?(?:\s+\d{4})?\s*(?:\)|\])?\s*$",
        r"\s*[\(\[]\s*(?:original\s+)?(?:mono|stereo)\s+reference\s+master\s*[\)\]]\s*$",
        r"\s*[-–—:]\s*(?:\d{4}\s+)?(?:mono|stereo)\s+(?:mix|master)\s*$",
        r"\s*[\(\[]\s*(?:mono|stereo)\s+(?:mix|master)\s*[\)\]]\s*$",
        r"\s*\((?:deluxe|expanded|anniversary|legacy)\s+edition\)\s*$",
        r"\s*[-–—:]\s*(?:5\.0|5\.1)\s+mix\s*$",
        r"\s*[\(\[]\s*(?:5\.0|5\.1)\s+mix\s*[\)\]]\s*$",
        r"\s*\((?:pitch-corrected|previously unreleased)\)\s*$",
    )
    changed = True
    while changed:
        changed = False
        for pattern in suffix_patterns:
            cleaned = re.sub(pattern, "", raw, flags=re.I)
            if cleaned != raw:
                raw, changed = cleaned.strip(), True
    return raw


def spotify_title_query_forms(title: str) -> list[str]:
    """Search raw and normalized title spellings without erasing take identity."""
    raw = str(title or "").strip()
    cleaned = strip_production_suffixes(raw)
    forms = [raw, cleaned]
    key, variant = normalize_song_title(cleaned) if cleaned else ("", None)
    if key:
        forms.append(key)
    if variant:
        forms.append(f"{key} {variant}")
    seen = set()
    return [x for x in forms if x and not (norm(x) in seen or seen.add(norm(x)))]


def normalize_song_title(title: str) -> tuple[str, str | None]:
    """Return composition lookup key and preserved version/arrangement qualifier."""
    raw = strip_production_suffixes(title)
    variant = None
    match = TAKE_RE.search(raw)
    if match:
        variant, raw = match.group(0).strip(" ()[]"), raw[:match.start()].strip()
    else:
        match = VARIANT_RE.search(raw)
        if match:
            variant, raw = norm(match.group(1)), raw[:match.start()].strip()
    if variant:
        take_match = re.search(r"(?:alternate\s+)?take\s*#?\s*(\d+[a-z]?)", variant, re.I)
        if take_match:
            variant = "take " + take_match.group(1).casefold()
        elif variant in {"alternate", "alternative", "alt", "alt take", "alternative take"}:
            variant = "alternate take"
        elif variant.startswith("breakdown"):
            variant = "breakdown"
    raw = re.sub(r"\s*[-–—]\s*instrumental\s*$", "", raw, flags=re.I)
    key = norm(raw)
    # A Love Supreme appears under both "Part I: Acknowledgment" and
    # "A Love Supreme, Pt. I - Acknowledgement" across editions.
    is_als_movement = bool(re.match(r"^(?:a love supreme pt|part (?:i|ii|iii|iv|1|2|3|4)) ", key))
    if is_als_movement:
        key = re.sub(r"^a love supreme pt (?:i|ii|iii|iv|1|2|3|4)\s+", "", key)
        key = re.sub(r"^part (?:i|ii|iii|iv|1|2|3|4)\s+", "", key)
        key = re.sub(r"\backnowledgement\b", "acknowledgment", key)
    key = re.sub(r"^introduction by andre francis$", "introduction", key)
    key = {"better get hit in your soul": "better git it in your soul"}.get(key, key)
    key = re.sub(r"\bcolours\b", "colors", key)
    return key, variant

def duration_compatible(a: int | None, b: int | None, tolerance_ms: int = 2000) -> bool:
    return a is not None and b is not None and abs(int(a) - int(b)) <= tolerance_ms


def safe_artist_credit(credit: Any) -> list[dict[str, Any]]:
    result = []
    if not isinstance(credit, list):
        return result
    for item in credit:
        if not isinstance(item, dict):
            continue
        artist = item.get("artist") or {}
        if not isinstance(artist, dict): artist = {}
        name = item.get("name") or artist.get("name")
        if name:
            result.append({
                "name": str(name), "mbid": artist.get("id"),
                "entity_type": artist.get("type"),
                "joinphrase": item.get("joinphrase", ""),
            })
    return result


def flatten_credit(credits: list[dict[str, Any]]) -> str:
    return "".join(x["name"] + x.get("joinphrase", "") for x in credits).strip()


class MusicBrainzRateLimitDeferred(RuntimeError):
    """A long MusicBrainz Retry-After must be deferred, not slept through inline."""


class MusicBrainz:
    def __init__(self, pause: float = 1.1):
        self.session = requests.Session()
        self.pause = max(1.0, pause)
        self.last_request = 0.0

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        wait = self.pause - (time.monotonic() - self.last_request)
        if wait > 0:
            time.sleep(wait)
        url = MB_API + path
        last_error: Exception | None = None
        for attempt in range(6):
            try:
                request_started = time.monotonic()
                print(f"[MusicBrainz] GET {path} (attempt {attempt + 1}/6)", flush=True)
                response = self.session.get(
                    url, params={**(params or {}), "fmt": "json"},
                    headers={"User-Agent": UA, "Accept": "application/json"},
                    timeout=35,
                )
                self.last_request = time.monotonic()
                elapsed = time.monotonic() - request_started
                print(f"[MusicBrainz] {path} -> HTTP {response.status_code} in {elapsed:.2f}s", flush=True)
                if response.status_code in (429, 503, 500, 502, 504):
                    if attempt == 5:
                        response.raise_for_status()
                    raw_retry = response.headers.get("Retry-After")
                    delay = float(2 ** attempt)
                    if raw_retry:
                        try:
                            delay = max(0.0, float(raw_retry))
                        except (TypeError, ValueError):
                            try:
                                retry_at = parsedate_to_datetime(raw_retry)
                                if retry_at.tzinfo is None:
                                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                                delay = max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
                            except (TypeError, ValueError, OverflowError):
                                pass
                    if delay > 120:
                        raise MusicBrainzRateLimitDeferred(
                            f"MusicBrainz {path} rate-limited; retry after {delay:g}s."
                        )
                    print(f"[MusicBrainz] Respecting Retry-After/backoff for {delay:.1f}s", flush=True)
                    time.sleep(delay)
                    continue
                response.raise_for_status()
                return response.json()
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                elapsed = time.monotonic() - request_started
                print(f"[MusicBrainz] {path} -> {type(exc).__name__} after {elapsed:.2f}s: {exc}", flush=True)
                if isinstance(exc, requests.HTTPError) and exc.response is not None:
                    status = exc.response.status_code
                    if 400 <= status < 500 and status != 429:
                        raise RuntimeError(f"MusicBrainz rejected request ({status}) for {url}: {exc}") from exc
                if attempt == 5:
                    break
                delay = min(30, 2 ** attempt)
                print(f"[MusicBrainz] Retrying {path} after {delay}s backoff", flush=True)
                time.sleep(delay)
        raise RuntimeError(f"MusicBrainz request failed: {url}: {last_error}")

    def find_release(self, title: str, artist: str,
                     album: dict[str, Any] | None = None) -> dict[str, Any]:
        """Search multiple MusicBrainz query forms and reject unresolved edition ambiguity."""
        album = album or {}
        aliases = album.get("musicbrainz_release_title_aliases", []) or []
        titles = [title, *[str(x) for x in aliases if x]]
        query_tiers = []
        for candidate_title in titles:
            query_tiers.extend([
                ("exact_title_artist", f'release:"{candidate_title}" AND artist:"{artist}"'),
                ("title_artist", f'release:{candidate_title} AND artist:"{artist}"'),
                ("exact_title", f'release:"{candidate_title}"'),
            ])
        unique_queries, seen_queries = [], set()
        for tier, query in query_tiers:
            if query.casefold() not in seen_queries:
                seen_queries.add(query.casefold())
                unique_queries.append((tier, query))
        hits, attempts, truncated_queries = {}, [], []
        for tier, query in unique_queries:
            offset, query_count = 0, None
            while offset < 300:
                result = self.get("/release", {"query": query, "limit": 100, "offset": offset,
                    "inc": "artist-credits+labels"})
                rows = result.get("releases", []) or []
                if result.get("count") is not None:
                    query_count = int(result["count"])
                attempts.append({"tier": tier, "query": query, "offset": offset,
                                 "result_count": len(rows), "total": query_count})
                for row in rows:
                    if row.get("id"):
                        hits[row["id"]] = row
                if not rows:
                    break
                offset += len(rows)
                if query_count is None or offset >= query_count:
                    break
            if query_count is not None and offset < query_count:
                truncated_queries.append({"tier": tier, "query": query,
                                          "retrieved": offset, "total": query_count})
        if truncated_queries:
            raise RuntimeError(f"MusicBrainz release search exceeded safe paging limit; refusing to guess: {truncated_queries}")
        if not hits:
            raise RuntimeError(f"No MusicBrainz release search result for {title} / {artist}; queries={attempts}")

        original = album.get("original_release") or {}
        target_year = original.get("release_year") or album.get("release_year")
        try:
            target_year = int(str(target_year)[:4]) if target_year else None
        except (TypeError, ValueError):
            target_year = None
        target_country = str(original.get("country") or "").casefold()
        target_label, target_catalog = norm(original.get("label") or ""), norm(original.get("catalog_number") or "")
        ranked = []
        for release in hits.values():
            credit_text = flatten_credit(safe_artist_credit(release.get("artist-credit")))
            release_title_key, release_title_variant = normalize_song_title(str(release.get("title") or ""))
            title_match = any(
                (release_title_key, norm(release_title_variant or "")) ==
                (normalize_song_title(x)[0], norm(normalize_song_title(x)[1] or ""))
                for x in titles
            )
            artist_key = norm(credit_text)
            artist_match = bool(artist_key and (
                artist_key == norm(artist) or norm(artist) in artist_key or artist_key in norm(artist)))
            if not title_match or not artist_match:
                continue
            event_rows = release.get("release-events") or []
            event_dates = [str(x.get("date")) for x in event_rows
                           if isinstance(x, dict) and x.get("date")]
            date = str(release.get("date") or (min(event_dates) if event_dates else ""))
            try:
                year = int(date[:4])
            except (TypeError, ValueError):
                year = None
            score = 100
            if target_year and year:
                score += max(-30, 35 - 10 * abs(target_year - year))
            elif target_year:
                score -= 15
            event_countries = []
            for event in event_rows:
                if not isinstance(event, dict):
                    continue
                area = event.get("area") or {}
                if isinstance(area, dict):
                    event_countries.extend(str(x).casefold() for x in (area.get("iso-3166-1-codes") or []))
                    if area.get("name"):
                        event_countries.append(str(area["name"]).casefold())
            release_country = str(release.get("country") or "").casefold()
            if target_country and (release_country == target_country or target_country in event_countries):
                score += 15
            label_rows = release.get("label-info") or []
            labels = [norm((x.get("label") or {}).get("name") or "") for x in label_rows if isinstance(x, dict)]
            catalogs = [norm(x.get("catalog-number") or "") for x in label_rows if isinstance(x, dict)]
            if target_label and any(target_label == x or target_label in x or x in target_label for x in labels if x):
                score += 15
            if target_catalog and target_catalog in catalogs:
                score += 25
            ranked.append((score, year or 9999, release))
        ranked.sort(key=lambda x: (-x[0], x[1], str(x[2].get("id") or "")))
        if not ranked:
            raise RuntimeError(f"MusicBrainz returned results, but none matched exact title and artist credit for {title} / {artist}")
        best_score = ranked[0][0]
        best = [row for score, _, row in ranked if score == best_score]
        if len(best) != 1:
            summary = [{"id": row.get("id"), "title": row.get("title"), "date": row.get("date"),
                        "country": row.get("country"), "score": score}
                       for score, _, row in ranked[:10]]
            raise RuntimeError(f"Ambiguous MusicBrainz release match for {title} / {artist}; refusing to guess: {summary}")
        selected = best[0]
        selected["search_diagnostics"] = {"strategy": "multi_tier_exact_artist_edition_ranked",
            "queries": attempts, "candidate_count": len(hits), "target_year": target_year,
            "selected_score": best_score}
        return selected

    def release(self, mbid: str) -> dict[str, Any]:
        return self.get(f"/release/{mbid}", {
            "inc": "recordings+artist-credits+labels+release-groups+url-rels+release-group-level-rels+recording-level-rels+work-rels+work-level-rels+artist-rels+isrcs"
        })

    def recording(self, mbid: str) -> dict[str, Any]:
        return self.get(f"/recording/{mbid}", {
            "inc": "artist-credits+releases+isrcs+url-rels+artist-rels+work-rels+work-level-rels"
        })

    def artist(self, mbid: str) -> dict[str, Any]:
        return self.get(f"/artist/{mbid}", {"inc": "url-rels+artist-rels+aliases"})

    def work(self, mbid: str) -> dict[str, Any]:
        return self.get(f"/work/{mbid}", {"inc": "artist-rels+url-rels"})


def relation_people(recording: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    performers, composers, lyricists = [], [], []
    for rel in recording.get("relations", []) or []:
        if not isinstance(rel, dict):
            continue
        target = rel.get("artist") or rel.get("work") or {}
        if not isinstance(target, dict):
            continue
        name = target.get("name") or target.get("title")
        if not name:
            continue
        kind = (rel.get("type") or "").casefold()
        attrs = rel.get("attributes") or []
        if "performer" in kind or "vocal" in kind or "instrument" in kind or "musician" in kind:
            performers.append({"name": name, "mbid": target.get("id"), "instruments": attrs, "source":"MusicBrainz"})
        elif "composer" in kind:
            composers.append({"name":name,"mbid":target.get("id"),"source":"MusicBrainz"})
        elif "lyricist" in kind or "writer" in kind:
            lyricists.append({"name":name,"mbid":target.get("id"),"source":"MusicBrainz"})
        # Some work-level relationships are nested on the linked work entity.
        work_entity = rel.get("work") or {}
        if not isinstance(work_entity, dict):
            continue
        for work_rel in work_entity.get("relations", []) or []:
            if not isinstance(work_rel, dict):
                continue
            person = work_rel.get("artist") or {}
            if not isinstance(person, dict):
                continue
            person_name = person.get("name")
            role = (work_rel.get("type") or "").casefold()
            if person_name and "composer" in role:
                composers.append({"name":person_name,"mbid":person.get("id"),"source":"MusicBrainz"})
            elif person_name and ("lyricist" in role or "writer" in role):
                lyricists.append({"name":person_name,"mbid":person.get("id"),"source":"MusicBrainz"})
    return dedupe_people(performers), dedupe_people(composers), dedupe_people(lyricists)


def dedupe_people(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    out = []
    for row in rows:
        key = row.get("mbid") or norm(row["name"])
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


def spotify_id_from_relations(recording: dict[str, Any]) -> str | None:
    for rel in recording.get("relations", []) or []:
        if not isinstance(rel, dict):
            continue
        url_obj = rel.get("url") or {}
        if not isinstance(url_obj, dict):
            continue
        url = url_obj.get("resource", "")
        match = re.search(r"open\.spotify\.com/(?:intl-[^/]+/)?track/([A-Za-z0-9]{22})", url)
        if match:
            return match.group(1)
    return None


def wikidata_id_from_artist(artist: dict[str, Any]) -> str | None:
    for rel in artist.get("relations", []) or []:
        if not isinstance(rel, dict):
            continue
        url_obj = rel.get("url") or {}
        if not isinstance(url_obj, dict):
            continue
        url = url_obj.get("resource", "")
        match = re.search(r"wikidata\.org/wiki/(Q\d+)", url)
        if match:
            return match.group(1)
    return None


def wikidata_life_dates(qid: str | None) -> tuple[str | None, str | None]:
    if not qid:
        return None, None
    response = requests.get(f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json",
                            headers={"User-Agent": UA}, timeout=25)
    response.raise_for_status()
    entity = response.json().get("entities", {}).get(qid, {})
    claims = entity.get("claims", {})
    def year(prop: str) -> str | None:
        try:
            value = claims[prop][0]["mainsnak"]["datavalue"]["value"]["time"]
            match = re.match(r"^[+-]?(\d{4})-", value)
            return match.group(1) if match else None
        except (KeyError, IndexError, TypeError):
            return None
    return year("P569"), year("P570")


def person_dates(name: str, mbid: str | None, cache: dict[str, Any], mb: MusicBrainz) -> dict[str, Any]:
    key = "mb:" + mbid if mbid else "name:" + norm(name)
    if key in cache:
        return cache[key]
    qid = None
    if mbid:
        try:
            qid = wikidata_id_from_artist(mb.artist(mbid))
        except Exception:
            qid = None
    if not qid:
        try:
            result = requests.get("https://www.wikidata.org/w/api.php",
                params={"action":"wbsearchentities","search":name,"language":"en","format":"json","limit":5},
                headers={"User-Agent":UA}, timeout=20).json()
            candidates = result.get("search", [])
            exact = next((x for x in candidates if norm(x.get("label","")) == norm(name)), None)
            qid = exact.get("id") if exact else None
        except Exception:
            qid = None
    birth = death = None
    try:
        birth, death = wikidata_life_dates(qid)
    except Exception:
        pass
    current_year=datetime.now(timezone.utc).year
    life_dates=f"{birth}-{death or ''}" if birth and death else (f"{birth}-" if birth and current_year-int(birth)<110 else None)
    entry = {"name":name,"mbid":mbid,"wikidata_id":qid,"birth_year":birth,"death_year":death,"life_dates":life_dates,"life_dates_source":"Wikidata" if qid else None,"life_dates_source_url":f"https://www.wikidata.org/wiki/{qid}" if qid else None}
    cache[key] = entry
    return entry


def spotify_retry_after(response: requests.Response, fallback: float) -> float:
    """Honor Spotify's Retry-After value (seconds or HTTP date) without truncating it."""
    raw = response.headers.get("Retry-After")
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            try:
                retry_at = parsedate_to_datetime(raw)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return max(0.0, float(fallback))


def spotify_api_get(url: str, token: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Authenticated Spotify GET with quota-aware 429 handling and bounded retries.

    Spotify's Retry-After is a minimum wait, not a suggested backoff to cap.
    Short rate limits are retried only after the full delay. Long waits and
    account-quota blocks are surfaced so the caller can checkpoint and defer.
    """
    headers = {"Authorization": "Bearer " + token, "User-Agent": UA}
    response = None
    for attempt in range(3):
        response = requests.get(url, params=params, headers=headers, timeout=15)
        if response.status_code == 403 and attempt == 0:
            print(f"[Spotify] HTTP 403 for {url}; one short retry before falling back", flush=True)
            time.sleep(1)
            continue
        if response.status_code == 429:
            reason = spotify_rate_limit_reason(response)
            delay = spotify_retry_after(response, 1)
            if reason == "QUOTA_EXCEEDED" or delay > SPOTIFY_MAX_INLINE_RETRY_AFTER_SECONDS or attempt == 2:
                raise SpotifyRateLimitError(response, reason, delay)
            time.sleep(delay)
            continue
        if response.status_code in (500, 502, 503, 504):
            if attempt == 2:
                response.raise_for_status()
            time.sleep(min(5.0, spotify_retry_after(response, 2 ** attempt)))
            continue
        response.raise_for_status()
        return response.json()
    response.raise_for_status()
    return response.json()


def select_spotify_album_candidate(items: list[dict[str, Any]], title: str, artist: str,
                                   expected_track_count: int | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Select a unique edition-aware album; never substitute a live album for a studio one."""
    target_key, target_variant = normalize_song_title(title)
    exact = []
    for item in items:
        candidate_key, candidate_variant = normalize_song_title(str(item.get("name") or ""))
        if candidate_key != target_key or norm(candidate_variant or "") != norm(target_variant or ""):
            continue
        artists = [norm(str(x.get("name") or "")) for x in item.get("artists", []) if isinstance(x, dict)]
        artist_key = norm(artist)
        if not artist_key or not any(a == artist_key or a in artist_key or artist_key in a for a in artists):
            continue
        exact.append(item)
    same_length = [x for x in exact if expected_track_count and x.get("total_tracks") == expected_track_count]
    pool = same_length if same_length else exact
    diagnostics = {
        "edition_aware_album_candidates": [{
            "id": x.get("id"), "name": x.get("name"),
            "artists": [a.get("name") for a in x.get("artists", []) if isinstance(a, dict)],
            "total_tracks": x.get("total_tracks"), "release_date": x.get("release_date")
        } for x in exact],
        "expected_track_count": expected_track_count,
        "selection": "unique_album_artist_and_track_count" if same_length else "unique_album_artist"
    }
    if len(pool) == 1 and SPOTIFY_ID_RE.fullmatch(str(pool[0].get("id") or "")):
        diagnostics["status"] = "matched"
        return pool[0], diagnostics
    diagnostics["status"] = "ambiguous" if pool else "no_match"
    return None, diagnostics


def spotify_search_album(title: str, artist: str, expected_track_count: int,
                         token: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Search raw and normalized title forms, then aggregate before selecting."""
    all_items, queries = {}, []
    query_pages = []
    for title_form in spotify_title_query_forms(title):
        query = f'album:"{title_form}" artist:"{artist}"'
        queries.append(query)
        items, page_info = spotify_search_items(query, "album", token)
        query_pages.append({"query": query, **page_info})
        if page_info["truncated"]:
            return None, {"strategy": "multi_tier_album_search", "queries": query_pages,
                          "result_count": len(all_items) + len(items),
                          "status": "incomplete_search"}
        for item in items:
            if item.get("id"):
                all_items[item["id"]] = item
    album, diagnostics = select_spotify_album_candidate(
        list(all_items.values()), title, artist, expected_track_count)
    diagnostics.update({"strategy": "multi_tier_album_search", "queries": query_pages,
                        "result_count": len(all_items)})
    return album, diagnostics

def fetch_spotify_album_api(album_id: str, token: str) -> list[dict[str, Any]]:
    """Fetch an album's complete ordered tracklist through Spotify's batch endpoint."""
    tracks = []
    offset = 0
    while True:
        payload = spotify_api_get(
            f"https://api.spotify.com/v1/albums/{album_id}/tracks", token,
            {"limit": 50, "offset": offset, "market": "US"})
        page = payload.get("items", [])
        tracks.extend(page)
        offset += len(page)
        if not payload.get("next") or not page:
            break
    return tracks


def apply_spotify_album_tracklist(tracks: list[dict[str, Any]], candidates: list[dict[str, Any]],
                                  album_artist: str | None) -> list[dict[str, Any]]:
    """Fill only confident album-track matches; leave all other tracks for fallback search."""
    matched = []
    for track in tracks:
        if track.get("spotify_track_id"):
            continue
        spotify_id = match_spotify_album_track(
            track, candidates, int(track.get("position") or 1), album_artist)
        if spotify_id and SPOTIFY_ID_RE.fullmatch(str(spotify_id)):
            track["spotify_track_id"] = spotify_id
            track.setdefault("sources", []).append({
                "field": "spotify_track_id", "source": "Spotify Web API album tracklist",
                "url": f"https://open.spotify.com/track/{spotify_id}",
                "locator": f"Spotify album tracklist position {track.get('position')}"})
            matched.append({"title": track.get("title"), "spotify_track_id": spotify_id})
    return matched


def spotify_stage_is_complete(report: dict[str, Any]) -> bool:
    tracks = report.get("tracks") or []
    if os.getenv("ATLAS_SKIP_SPOTIFY_LOOKUPS", "").casefold() in {"1", "true", "yes", "on"}:
        return bool(tracks)
    return bool(tracks) and all(SPOTIFY_ID_RE.fullmatch(str(track.get("spotify_track_id") or "")) for track in tracks)


def spotify_token() -> str:
    client_id, secret = os.getenv("SPOTIFY_CLIENT_ID"), os.getenv("SPOTIFY_CLIENT_SECRET")
    if not client_id or not secret:
        raise RuntimeError("SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET are not configured")
    response = None
    for attempt in range(3):
        response = requests.post("https://accounts.spotify.com/api/token",
            data={"grant_type":"client_credentials"}, auth=(client_id,secret), timeout=15)
        if response.status_code == 429:
            reason = spotify_rate_limit_reason(response)
            delay = spotify_retry_after(response, 1)
            if reason == "QUOTA_EXCEEDED" or delay > SPOTIFY_MAX_INLINE_RETRY_AFTER_SECONDS or attempt == 2:
                raise SpotifyRateLimitError(response, reason, delay)
            time.sleep(delay)
            continue
        if response.status_code in (500, 502, 503, 504):
            if attempt == 2:
                response.raise_for_status()
            time.sleep(min(5.0, spotify_retry_after(response, 2 ** attempt)))
            continue
        response.raise_for_status()
        break
    return response.json()["access_token"]


def spotify_search_query_tiers(track: dict[str, Any]) -> list[tuple[str, str]]:
    """ISRC-first search followed by raw, normalized, artist-credit and album-context tiers."""
    title = str(track.get("title") or "").strip()
    album = str(track.get("primary_release_title") or track.get("album_title") or "").strip()
    artists = []
    for value in [track.get("artist")] + [
        x.get("name") for x in (track.get("artist_credits") or []) if isinstance(x, dict)
    ]:
        value = str(value or "").strip()
        if value and norm(value) not in {norm(x) for x in artists}:
            artists.append(value)
    tiers, seen_isrcs = [], set()
    for isrc in track.get("isrcs", []) or []:
        value = str(isrc or "").strip().upper()
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", value) and value not in seen_isrcs:
            seen_isrcs.add(value)
            tiers.append((f"isrc_{value}", f"isrc:{value}"))
    for index, title_form in enumerate(spotify_title_query_forms(title)):
        title_label = "raw" if index == 0 else f"normalized_{index}"
        for artist_index, artist in enumerate(artists):
            artist_label = "primary" if artist_index == 0 else f"credit_{artist_index}"
            tiers.append((f"{title_label}_{artist_label}",
                          f'track:"{title_form}" artist:"{artist}"'))
        if album:
            tiers.append((f"{title_label}_album", f'track:"{title_form}" album:"{album}"'))
    if title and artists:
        tiers.append(("broad_title_artist", f'{title} {artists[0]}'))
    if title:
        tiers.append(("title_only", f'track:"{title}"'))
    seen = set()
    return [(name, query) for name, query in tiers
            if not (query.casefold() in seen or seen.add(query.casefold()))]


def spotify_candidate_identity(track: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int, dict[str, Any]]:
    """Require normalized title+variant, artist and near-identical duration."""
    target_key, target_variant = normalize_song_title(str(track.get("title") or ""))
    candidate_key, candidate_variant = normalize_song_title(str(candidate.get("name") or ""))
    title_ok = target_key == candidate_key and norm(target_variant or "") == norm(candidate_variant or "")
    wanted_artists = [norm(str(track.get("artist") or ""))]
    wanted_artists.extend(norm(str(x.get("name") or "")) for x in track.get("artist_credits", [])
                           if isinstance(x, dict))
    wanted_artists = [x for x in wanted_artists if x]
    candidate_artists = [norm(str(x.get("name") or "")) for x in candidate.get("artists", [])
                         if isinstance(x, dict) and x.get("name")]
    artist_ok = bool(wanted_artists and candidate_artists and any(
        wanted == actual or wanted in actual or actual in wanted
        for wanted in wanted_artists for actual in candidate_artists))
    target_duration, candidate_duration = track.get("duration_ms"), candidate.get("duration_ms")
    duration_delta = (abs(int(target_duration) - int(candidate_duration))
                      if target_duration is not None and candidate_duration is not None else None)
    tolerance = int(track.get("spotify_duration_tolerance_ms") or 10000)
    duration_ok = duration_delta is not None and duration_delta <= tolerance
    album_name = norm(str(track.get("primary_release_title") or track.get("album_title") or ""))
    candidate_album = norm(str((candidate.get("album") or {}).get("name") or ""))
    album_ok = bool(album_name and candidate_album and album_name == candidate_album)
    accepted = title_ok and artist_ok and duration_ok
    score = (100 if title_ok else 0) + (35 if artist_ok else 0) + (25 if duration_ok else 0) + (15 if album_ok else 0)
    return accepted, score, {"title_match": title_ok, "target_variant": target_variant,
                             "candidate_variant": candidate_variant, "artist_match": artist_ok,
                             "duration_delta_ms": duration_delta, "duration_tolerance_ms": tolerance,
                             "album_match": album_ok}


def spotify_search_items(query: str, search_type: str, token: str,
                         max_results: int = 200) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Page Spotify search results; never treat a truncated result window as unique."""
    result_key = "tracks" if search_type == "track" else "albums"
    items, offset, total, truncated = [], 0, None, False
    while offset < max_results:
        payload = spotify_api_get("https://api.spotify.com/v1/search", token,
            {"q": query, "type": search_type, "limit": 50, "offset": offset})
        result = payload.get(result_key, {}) or {}
        page = result.get("items", []) or []
        has_next = bool(result.get("next"))
        items.extend(page)
        if result.get("total") is not None:
            total = int(result["total"])
        offset += len(page)
        if not page:
            truncated = has_next or (total is not None and offset < total)
            break
        if total is not None and offset >= total:
            break
        if not has_next and (total is None or offset >= total):
            break
        if offset >= max_results:
            truncated = True
            break
    if total is not None and len(items) < total:
        truncated = True
    return items, {"total": total, "retrieved": len(items), "truncated": truncated}


def spotify_search_hierarchical(track: dict[str, Any], token: str, max_tiers: int | None = None) -> tuple[str | None, dict[str, Any]]:
    """Run increasingly broad Spotify searches, stopping at the first unambiguous tier."""
    headers = {"Authorization": "Bearer " + token, "User-Agent": UA}
    diagnostics = {"strategy": "hierarchical", "queries": [], "status": "no_match"}
    tiers = spotify_search_query_tiers(track)
    if max_tiers is not None:
        tiers = tiers[:max_tiers]
    for tier, query in tiers:
        candidates, page_info = spotify_search_items(query, "track", token)
        diagnostics["queries"].append({"tier": tier, "query": query, **page_info})
        if page_info["truncated"]:
            diagnostics["status"] = "incomplete_search"
            diagnostics["incomplete_tier"] = tier
            return None, diagnostics
        ranked = []
        for candidate in candidates:
            accepted, score, evidence = spotify_candidate_identity(track, candidate)
            if accepted and SPOTIFY_ID_RE.fullmatch(str(candidate.get("id") or "")):
                ranked.append((score, candidate, evidence))
        diagnostics["queries"][-1]["candidate_count"] = len(candidates)
        diagnostics["queries"][-1]["accepted_candidates"] = [{"id": c.get("id"), "title": c.get("name"),
                "artists": [a.get("name") for a in c.get("artists", []) if isinstance(a, dict)],
                "duration_ms": c.get("duration_ms"), "score": score, **evidence}
                for score, c, evidence in ranked]
        if len(ranked) == 1:
            diagnostics["status"] = "matched"
            diagnostics["matched_tier"] = tier
            return ranked[0][1]["id"], diagnostics
        if len(ranked) > 1:
            diagnostics["status"] = "ambiguous"
            # Do not broaden a tier that already returned multiple credible
            # recording identities; a wider search cannot resolve ambiguity.
            return None, diagnostics
    return None, diagnostics



class ScriptParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.current = []
        self.scripts = []
    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.inside, self.current = True, []
    def handle_endtag(self, tag):
        if tag == "script" and self.inside:
            self.scripts.append("".join(self.current))
            self.inside = False
    def handle_data(self, data):
        if self.inside:
            self.current.append(data)


def spotify_track_objects(value: Any):
    if isinstance(value, dict):
        uri = value.get("uri")
        track_id = value.get("id")
        if isinstance(uri, str) and uri.startswith("spotify:track:"):
            track_id = uri.rsplit(":", 1)[-1]
        name = value.get("name") or value.get("title")
        if (value.get("type") == "track" or (isinstance(uri, str) and uri.startswith("spotify:track:"))) and isinstance(track_id, str) and SPOTIFY_ID_RE.fullmatch(track_id) and isinstance(name, str):
            artists = value.get("artists") or value.get("artist") or value.get("subtitle") or []
            if isinstance(artists, str):
                artists = [{"name": artists}]
            elif isinstance(artists, dict):
                artists = [artists]
            yield {"id":track_id,"name":name,"artists":artists,
                   "duration_ms":value.get("duration_ms") or value.get("durationMs") or value.get("duration")}
        for child in value.values():
            yield from spotify_track_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from spotify_track_objects(child)


def spotify_album_id(release: dict[str, Any]) -> str | None:
    release_group = release.get("release-group") or {}
    if not isinstance(release_group, dict):
        release_group = {}
    relations = (release.get("relations", []) or []) + (release_group.get("relations", []) or [])
    for rel in relations:
        if not isinstance(rel, dict):
            continue
        url_obj = rel.get("url") or {}
        if not isinstance(url_obj, dict):
            continue
        resource = url_obj.get("resource", "")
        match = re.search(r"open\.spotify\.com/(?:intl-[^/]+/)?album/([A-Za-z0-9]{22})", resource)
        if match:
            return match.group(1)
    return None


def spotify_release_ids_for_album(report: dict[str, Any], album: dict[str, Any],
                                  seed_release_id: str) -> list[str]:
    release_ids = [seed_release_id]
    release_ids.extend(album.get("edition_release_ids", []) or [])
    for candidate in (report.get("release_history") or {}).get("bonus_track_candidates", []):
        release_ids.append(candidate.get("first_release_id"))
        release_ids.extend(x.get("release_id") for x in candidate.get("release_appearances", [])[:2])
    for track in report.get("tracks", []):
        release_ids.extend(x.get("release_id") for x in track.get("release_appearances", [])[:1])
    return list(dict.fromkeys(x for x in release_ids if x))


def spotify_album_id_for_release(release: dict[str, Any], album: dict[str, Any],
                               release_id: str, seed_release_id: str) -> str | None:
    """Prefer pinned Spotify IDs over incidental MusicBrainz URL relationships."""
    if release_id == seed_release_id:
        return album.get("spotify_album_id") or spotify_album_id(release)
    return (album.get("edition_spotify_album_ids") or {}).get(release_id) or spotify_album_id(release)


def fetch_spotify_album(album_id: str) -> list[dict[str, Any]]:
    url = f"https://open.spotify.com/embed/album/{album_id}?utm_source=generator&theme=0"
    response = None
    for attempt in range(2):
        response = requests.get(url, headers={
            "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept":"text/html,application/xhtml+xml,*/*",
        }, timeout=15)
        if response.status_code == 403 and attempt == 0:
            time.sleep(1)
            continue
        if response.status_code in (500, 502, 503, 504) and attempt == 0:
            time.sleep(1)
            continue
        response.raise_for_status()
        break
    if response is None:
        raise RuntimeError("Spotify album embed request returned no response")
    parser = ScriptParser()
    parser.feed(response.text)
    found = {}
    for script in parser.scripts:
        try:
            payload = json.loads(script)
        except (ValueError, TypeError):
            continue
        for item in spotify_track_objects(payload):
            found[item["id"]] = item
    # The dedicated embed parser is a second extraction strategy for Spotify
    # page builds that serialize track objects outside the primary parser's
    # expected shape. Both parsers read the same official album embed response.
    if not found:
        from scripts.spotify_album_embed_match import parse_album
        for item in parse_album(response.text):
            found[item["id"]] = item
    return list(found.values())


def match_spotify_album_track(track: dict[str, Any], candidates: list[dict[str, Any]], position: int, album_artist: str | None = None) -> str | None:
    exact=[]
    at_position=[]
    near=[]
    target_key,target_variant=normalize_song_title(track.get("title",""))
    for index,candidate in enumerate(candidates,start=1):
        candidate_key,candidate_variant=normalize_song_title(candidate.get("name",""))
        duration_a=track.get("duration_ms")
        duration_b=candidate.get("duration_ms")
        difference=abs(int(duration_a)-int(duration_b)) if duration_a is not None and duration_b is not None else None
        position_match=index==position and (difference is None or difference<=60000)
        same_variant=norm(candidate_variant or "")==norm(target_variant or "")
        # A pinned edition's exact track position plus a near-exact duration
        # can resolve different labels for the same recording (e.g. "Breakdown"
        # versus "Take 6/Breakdown") without matching a different performance.
        position_variant_match=(index==position and difference is not None and difference<=2000)
        title_ok=candidate_key==target_key and (same_variant or position_variant_match)
        if not title_ok:
            continue
        candidate_artists=[norm(x.get("name","")) for x in candidate.get("artists",[]) if isinstance(x,dict)]
        wanted_artists=[norm(x.get("name","")) for x in track.get("artist_credits",[])]
        if album_artist:
            wanted_artists.append(norm(album_artist))
        artist_ok=not wanted_artists or not candidate_artists or any(w==a or w in a or a in w for w in wanted_artists for a in candidate_artists)
        if artist_ok:
            if difference is not None and difference<=2000:
                exact.append((index,candidate))
            if difference is not None and difference<=60000:
                near.append((index,candidate))
            if position_match:
                at_position.append((index,candidate))
        elif album_artist and candidate.get("id"):
            # A verified album embed can override inconsistent track-level artist
            # credits when the normalized title and near duration identify one track.
            if difference is not None and difference<=60000:
                near.append((index,candidate))
            if position_match:
                at_position.append((index,candidate))
    if len(at_position)==1:
        return at_position[0][1]["id"]
    if len(exact)==1:
        return exact[0][1]["id"]
    if len(near)==1:
        return near[0][1]["id"]
    return None

def recording_date_from_relations(recording):
    if not isinstance(recording,dict):
        return None
    event_dates=[]
    relation_dates=[]
    for rel in recording.get("relations",[]) or []:
        if not isinstance(rel,dict) or "recorded" not in (rel.get("type") or "").casefold():
            continue
        event=rel.get("event") or {}
        if isinstance(event,dict):
            date=event.get("date") or (event.get("life-span") or {}).get("begin")
            if date:
                event_dates.append(str(date))
        # MusicBrainz recording-location relationships commonly store the
        # session date on the relationship itself, not inside an event object.
        for date in (rel.get("begin"),rel.get("date"),rel.get("end")):
            if date:
                relation_dates.append(str(date))
    if event_dates:
        return sorted(event_dates)[0]
    return sorted(relation_dates)[0] if relation_dates else None


def research_bonus_track(candidate, album, mb, people_cache):
    recording=mb.recording(candidate["recording_mbid"])
    for relation in recording.get("relations",[]) or []:
        work_entity=relation.get("work") if isinstance(relation,dict) else None
        if isinstance(work_entity,dict) and work_entity.get("id") and not work_entity.get("relations"):
            try:
                relation["work"]=mb.work(work_entity["id"])
            except Exception:
                pass
    performers,composers,lyricists=relation_people(recording)
    artist_credits=safe_artist_credit(recording.get("artist-credit"))
    artist=flatten_credit(artist_credits) or candidate.get("artist") or album.get("artist")
    title=candidate.get("title") or recording.get("title") or ""
    duration=recording.get("length") or candidate.get("duration_ms")
    raw_isrcs=recording.get("isrcs") or []
    isrcs=[x if isinstance(x,str) else x.get("id") for x in raw_isrcs if isinstance(x,str) or isinstance(x,dict)]
    isrcs=[x for x in isrcs if x]
    releases=recording.get("releases") or []
    appearances=[{"title":x.get("title"),"date":x.get("date"),"release_mbid":x.get("id"),"release_id":x.get("id")} for x in releases if x.get("title")]
    appearances.extend(candidate.get("release_appearances",[]))
    appearances.append({"title":candidate.get("first_release_title"),"date":candidate.get("first_release_date"),
        "year":candidate.get("first_appearance_year"),"release_mbid":candidate.get("first_release_id")})
    unique={}
    for appearance in appearances:
        key=appearance.get("release_mbid") or (appearance.get("title"),appearance.get("date"))
        if key not in unique:
            unique[key]=appearance
    appearances=sorted(unique.values(),key=lambda x:x.get("date") or "9999")
    candidate["release_appearances"]=appearances
    dated=[x for x in appearances if x.get("date")]
    primary=min(dated,key=lambda x:x["date"]) if dated else {
        "title":candidate.get("first_release_title"),"date":candidate.get("first_release_date")}
    earliest_date=primary.get("date") or candidate.get("first_release_date") or candidate.get("first_appearance_year")
    composition_key,variant=normalize_song_title(title)
    variant=candidate.get("variant") or variant
    if variant=="live" and "live" not in title.casefold():
        title=title+" (Live)"
    track={
        "title":title,"position":candidate.get("spotify_position") or candidate.get("track_number") or 1,
        "disc_number":candidate.get("disc_number") or 1,"composition_key":composition_key,"variant":variant,
        "artist":artist,"artist_credits":artist_credits,"recording_mbid":candidate["recording_mbid"],
        "duration_ms":int(duration) if duration else None,
        "primary_release_title":primary.get("title") or candidate.get("first_release_title"),
        "earliest_release_year":str(earliest_date)[:4] if earliest_date else None,
        "recording_date":recording_date_from_relations(recording) or "not found yet",
        "composer":composers,"lyricist":lyricists,"personnel":performers,"isrcs":isrcs,
        "spotify_track_id":spotify_id_from_relations(recording),"release_appearances":appearances,
        "is_bonus":True,"from_release_label":candidate.get("first_appearance_label"),
        "first_appearance_year":candidate.get("first_appearance_year"),
        "bonus_release_id":candidate.get("first_release_id"),
        "sources":[
            {"field":"title","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{candidate["recording_mbid"]}'},
            {"field":"bonus_appearance","source":"MusicBrainz release edition","url":f'https://musicbrainz.org/release/{candidate.get("first_release_id")}'}
        ]
    }
    if candidate.get("source_override_url"):
        track["sources"].append({"field":"title/variant","source":"Curated source-backed identity override","url":candidate["source_override_url"],"locator":candidate.get("source_override_locator")})
    for person in performers+composers+lyricists:
        dates=person_dates(person["name"],person.get("mbid"),people_cache,mb)
        person.update({"birth_year":dates.get("birth_year"),"death_year":dates.get("death_year"),
                       "wikidata_id":dates.get("wikidata_id"),"life_dates":dates.get("life_dates"),"life_dates_source_url":dates.get("life_dates_source_url")})
    return track


def resolve_duplicate_candidates(candidates, original_tracks, mb):
    from scripts.rebuild_identity import same_recording
    merged=[]
    unresolved=[]
    for candidate in candidates:
        try:
            recording=mb.recording(candidate["recording_mbid"])
            performers,_,_=relation_people(recording)
            artist_credits=safe_artist_credit(recording.get("artist-credit"))
            title=candidate.get("title") or recording.get("title") or ""
            raw_isrcs=recording.get("isrcs") or []
            isrcs=[x if isinstance(x,str) else x.get("id") for x in raw_isrcs if isinstance(x,str) or isinstance(x,dict)]
            candidate_meta={
                "recording_mbid":candidate["recording_mbid"],"title":title,
                "composition_key":normalize_song_title(title)[0],"variant":normalize_song_title(title)[1],
                "artist":flatten_credit(artist_credits),"personnel":performers,
                "recording_date":recording_date_from_relations(recording) or "not found yet",
                "duration_ms":recording.get("length"),"isrcs":isrcs
            }
            reason="no original recording met the conservative identity rules"
            for original in original_tracks:
                if original.get("composition_key")!=candidate_meta["composition_key"]:
                    continue
                same,why=same_recording(candidate_meta,original)
                if same:
                    appearances=original.get("release_appearances",[])+candidate.get("release_appearances",[])
                    unique={}
                    for appearance in appearances:
                        key=appearance.get("release_mbid") or appearance.get("release_id") or (appearance.get("title"),appearance.get("date"))
                        if key not in unique: unique[key]=appearance
                    original["release_appearances"]=sorted(unique.values(),key=lambda x:x.get("date") or "9999")
                    merged.append({"recording_mbid":candidate["recording_mbid"],"merged_into":original.get("recording_mbid"),"reason":why})
                    break
                reason=why
            else:
                candidate["reason"]=reason
                unresolved.append(candidate)
        except Exception as exc:
            candidate["reason"]="could not retrieve identity evidence: "+str(exc)
            unresolved.append(candidate)
    return merged,unresolved


def apply_track_variant_overrides(history,album,report):
    candidates=history.get("duplicate_candidates",[])
    for override in album.get("track_variant_overrides",[]):
        candidate=next((x for x in candidates if x.get("recording_mbid")==override.get("recording_mbid")),None)
        if not candidate:
            report.setdefault("attempts",[]).append(source_record("Curated track identity override","recording_identity","candidate not found",override.get("source_url"),override.get("source_locator")))
            continue
        appearances=sorted(candidate.get("release_appearances",[]),key=lambda x:x.get("date") or "9999")
        first=appearances[0] if appearances else {}
        year=first.get("year") or (str(first.get("date",""))[:4] or None)
        candidate.update({
            "title":override.get("title") or candidate.get("title"),
            "variant":override.get("variant"),
            "first_release_id":first.get("release_id"),
            "first_release_title":first.get("title"),
            "first_release_date":first.get("date"),
            "first_appearance_year":year,
            "first_appearance_label":f'from {year} {first.get("edition_type") or "rerelease"}' if year else None,
            "disc_number":first.get("disc_number"),"track_number":first.get("track_number"),
            "spotify_position":first.get("spotify_position"),
            "source_override_url":override.get("source_url"),
            "source_override_locator":override.get("source_locator")
        })
        history.setdefault("bonus_track_candidates",[]).append(candidate)
        candidates.remove(candidate)
        report.setdefault("attempts",[]).append(source_record("Curated track identity override","recording_identity","reclassified as a distinct recording",override.get("source_url"),override.get("source_locator")))


def source_record(source: str, field: str, outcome: str, url: str | None = None, note: str | None = None) -> dict[str, Any]:
    return {"source":source,"field":field,"outcome":outcome,"url":url,"note":note,
            "checked_at":datetime.now(timezone.utc).isoformat()}


def apply_recording_date_overrides(album, report):
    overrides=album.get("recording_date_overrides") or {}
    by_title={norm(title):value for title,value in overrides.items()}
    for track in report.get("tracks",[]):
        if track.get("recording_date") and track.get("recording_date")!="not found yet":
            continue
        override=by_title.get(norm(track.get("title","")))
        if not override:
            continue
        if isinstance(override,str):
            override={"date":override}
        date=override.get("date")
        if not date:
            continue
        track["recording_date"]=str(date)
        if override.get("precision"):
            track["recording_date_precision"]=override["precision"]
        source_url=override.get("source_url")
        locator=override.get("source_locator")
        track.setdefault("sources",[]).append({
            "field":"recording_date","source":override.get("source","Curated sessionography override"),
            "url":source_url,"locator":locator
        })
        report.setdefault("attempts",[]).append(source_record(
            override.get("source","Curated sessionography override"),"recording_date",
            "populated from source-backed track override",source_url,locator
        ))


def apply_credit_overrides(album, report):
    missing=report.setdefault("missing",[])
    def add_people(track, role, values, default_source, default_url):
        if not values:
            return
        if isinstance(values,dict):
            values=[values]
        existing={norm(person.get("name","")) for person in track.get(role,[]) if person.get("name")}
        added=[]
        for value in values:
            person={"name":value} if isinstance(value,str) else dict(value)
            name=str(person.get("name") or "").strip()
            if not name or norm(name) in existing:
                continue
            person["source"]=person.get("source") or default_source
            if role=="personnel":
                person["instruments"]=person.get("instruments") or []
            track.setdefault(role,[]).append(person)
            existing.add(norm(name))
            added.append(name)
        if added:
            url=next((x.get("source_url") for x in values if isinstance(x,dict) and x.get("source_url")),None) or default_url
            track.setdefault("sources",[]).append({"field":role,"source":default_source,"url":url,"locator":"source-backed album-specific credit override"})
            report.setdefault("attempts",[]).append(source_record(default_source,role,"filled missing track credits",url,", ".join(added)))
            missing[:]=[item for item in missing if not (norm(item.get("track",""))==norm(track.get("title","")) and item.get("field")==role)]
    live_personnel=album.get("live_personnel") or []
    personnel_overrides={norm(title):value for title,value in (album.get("personnel_overrides") or {}).items()}
    composer_overrides={norm(title):value for title,value in (album.get("composer_overrides") or {}).items()}
    lyricist_overrides={norm(title):value for title,value in (album.get("lyricist_overrides") or {}).items()}
    personnel_replace_overrides={norm(title):value for title,value in (album.get("personnel_replace_overrides") or {}).items()}
    personnel_recording_overrides=album.get("personnel_recording_overrides") or {}
    composer_replace_overrides={norm(title):value for title,value in (album.get("composer_replace_overrides") or {}).items()}
    personnel_instrument_overrides={norm(title):value for title,value in (album.get("personnel_instrument_overrides") or {}).items()}
    non_composition_overrides={norm(title):value for title,value in (album.get("non_composition_overrides") or {}).items()}
    composer_note_overrides={norm(title):value for title,value in (album.get("composer_note_overrides") or {}).items()}
    live_personnel_source=album.get("live_personnel_source") or "Curated live ensemble credits"
    live_personnel_url=album.get("live_personnel_source_url")
    personnel_source=album.get("personnel_source") or "Curated session personnel credits"
    personnel_url=album.get("personnel_source_url")
    for track in report.get("tracks",[]):
        if track.get("is_bonus") and (track.get("variant")=="live" or "live" in norm(track.get("title",""))):
            add_people(track,"personnel",live_personnel,live_personnel_source,live_personnel_url)
        key=norm(track.get("title",""))
        if key in personnel_replace_overrides:
            track["personnel"]=[]
            add_people(track,"personnel",personnel_replace_overrides[key],personnel_source,personnel_url)
            missing[:] = [item for item in missing if not (
                norm(item.get("track","")) == norm(track.get("title",""))
                and item.get("field") == "personnel"
            )]
        if key in composer_replace_overrides:
            track["composer"]=[]
            add_people(track,"composer",composer_replace_overrides[key],"Curated composer credits",album.get("composer_source_url"))
        if key in composer_note_overrides:
            track["composer_note"]=str(composer_note_overrides[key])
        add_people(track,"personnel",personnel_overrides.get(key),personnel_source,personnel_url)
        add_people(track,"personnel",personnel_recording_overrides.get(track.get("recording_mbid")),personnel_source,personnel_url)
        add_people(track,"composer",composer_overrides.get(key), "Curated composer credits", album.get("composer_source_url"))
        add_people(track,"lyricist",lyricist_overrides.get(key), "Curated lyricist credits", album.get("lyricist_source_url"))
        instrument_map={
            norm(name):values
            for name,values in personnel_instrument_overrides.get(key,{}).items()
        }
        for person in track.get("personnel",[]):
            instruments=instrument_map.get(norm(person.get("name","")))
            if instruments:
                person["instruments"]=list(instruments)
                missing[:] = [item for item in missing if not (
                    norm(item.get("track","")) == norm(track.get("title",""))
                    and item.get("field") in {"personnel","personnel_instrument"}
                )]
        if key in non_composition_overrides:
            track["composer"]=[]
            track["composer_status"]="not_a_composition"
            track["composer_note"]=str(non_composition_overrides[key])
        if track.get("variant") == "spoken introduction" and not track.get("composer"):
            track["composer_status"] = "not_a_composition"
            track["composer_note"] = "Spoken introduction, not a musical composition; no composer is assigned."
            track.setdefault("sources", []).append({
                "field":"composer", "source":"MusicBrainz track title and artist credit",
                "url":None, "locator":"spoken introduction credited to the announcer"
            })
        if track.get("composer_status") == "not_a_composition" and track.get("composer_note"):
            missing[:] = [item for item in missing if not (
                norm(item.get("track","")) == norm(track.get("title","")) and item.get("field") == "composer"
            )]
        if track.get("personnel"):
            track["personnel_status"]="credited"
            if track.get("personnel_note"):
                track.pop("personnel_note",None)


def apply_lyricist_status_overrides(album, report):
    overrides={norm(k):str(v).casefold() for k,v in (album.get("lyricist_status_overrides") or {}).items()}
    missing=report.setdefault("missing",[])
    for track in report.get("tracks",[]):
        if track.get("lyricist"):
            track["lyricist_status"]="credited"
            continue
        status=overrides.get(norm(track.get("title","")),"unknown")
        track["lyricist_status"]=status
        if status in {"instrumental","no_lyrics","no_lyricist","not_applicable","confirmed_none"}:
            source={"field":"lyricist_status","source":"Curated track-content review",
                    "url":album.get("lyricist_status_source_url") or album.get("official_metadata_url"),
                    "locator":"Track reviewed as instrumental/no-lyrics; no lyricist credit applies."}
            track.setdefault("sources",[])
            if source not in track["sources"]:
                track["sources"].append(source)
            missing[:]=[item for item in missing if not (
                item.get("field")=="lyricist_status"
                and norm(item.get("track",""))==norm(track.get("title",""))
            )]
        elif status=="unknown" and not any(
            item.get("field")=="lyricist_status"
            and norm(item.get("track",""))==norm(track.get("title",""))
            for item in missing
        ):
            missing.append({"track":track.get("title"),"field":"lyricist_status",
                            "reason":"no lyricist credit found, but absence has not been confirmed"})
    report["publication_ready"]=not missing


def research_album(album: dict[str, Any], people_cache: dict[str, Any], checkpoint=None) -> dict[str, Any]:
    print(f"[research] Starting {album.get('title')} by {album.get('artist')}", flush=True)
    mb = MusicBrainz()
    searched = {"id": album["musicbrainz_release_id"]} if album.get("musicbrainz_release_id") else mb.find_release(album["title"], album["artist"], album)
    print(f"[research] Fetching MusicBrainz release {searched['id']}", flush=True)
    release = mb.release(searched["id"])
    print(f"[research] Loaded release metadata; building track report", flush=True)
    release_date = release.get("date") or searched.get("date")
    release_group = release.get("release-group") or {}
    first_album_date = release_group.get("first-release-date") or release_date
    release_artist = safe_artist_credit(release.get("artist-credit"))
    album_artist = flatten_credit(release_artist)
    report = checkpoint.load_report() if checkpoint else None
    if report and report.get("musicbrainz_release_id") == release.get("id"):
        print(f"[checkpoint] Resuming with {len(report.get('tracks', []))} saved tracks", flush=True)
        report["album"] = album
    else:
        original_release_override = album.get("original_release") or {}
        report = {"album":album,"musicbrainz_release_id":release.get("id"),
                  "original_release":{"id":original_release_override.get("id") or release.get("id"),
                      "title":original_release_override.get("title") or release.get("title") or album["title"],
                      "date":original_release_override.get("date") or release_date or "",
                      "artist":original_release_override.get("artist") or album_artist,
                      "release_group_id":release_group.get("id") or album.get("musicbrainz_release_group_id")},
                  "research_started":datetime.now(timezone.utc).isoformat(),
                  "tracks":[],"attempts":[],"missing":[],"sources":{"musicbrainz_release":release.get("id")}}
    completed_recordings = {str(t.get("recording_mbid")) for t in report.get("tracks", []) if t.get("recording_mbid")}
    spotify_album = spotify_album_id(release) or album.get('spotify_album_id')
    spotify_candidates = []
    media = release.get("media",[]) or []
    for disc_no, medium in enumerate(media,1):
        for pos, track_entry in enumerate(medium.get("tracks",[]) or [],1):
            rec = track_entry.get("recording") or {}
            if rec.get("id") and str(rec["id"]) in completed_recordings:
                print(f"[checkpoint] Reusing saved recording {pos}: {rec.get('title') or track_entry.get('title')}", flush=True)
                continue
            title = track_entry.get("title") or rec.get("title") or ""
            print(f"[stage:recording_metadata] Disc {disc_no}, track {pos}: {title}", flush=True)
            artist_credits = safe_artist_credit(rec.get("artist-credit")) or safe_artist_credit(track_entry.get("artist-credit")) or release_artist
            artist = flatten_credit(artist_credits)
            duration = rec.get("length") or track_entry.get("length")
            recording = {}
            if rec.get("id"):
                try:
                    recording = mb.recording(rec["id"])
                    # Fetch linked work writer relationships where the recording
                    # response only supplied the work identity.
                    for relation in recording.get("relations",[]) or []:
                        work_entity=relation.get("work") if isinstance(relation,dict) else None
                        if isinstance(work_entity,dict) and work_entity.get("id") and not work_entity.get("relations"):
                            try:
                                relation["work"]=mb.work(work_entity["id"])
                            except Exception:
                                pass
                except Exception as exc:
                    report["attempts"].append(source_record("MusicBrainz","recording_relationships","unavailable",note=str(exc)))
            # Release-level recording-level-rels and work-level-rels embed
            # track-specific personnel/work relationships on each recording.
            performers, composers, lyricists = relation_people(rec)
            if not performers and not composers and not lyricists:
                performers, composers, lyricists = relation_people(recording)
            raw_isrcs=recording.get("isrcs") or rec.get("isrcs") or []
            isrcs=[x if isinstance(x,str) else x.get("id") for x in raw_isrcs if isinstance(x,str) or isinstance(x,dict)]
            isrcs=[x for x in isrcs if x]
            spotify_id = spotify_id_from_relations(rec) or spotify_id_from_relations(recording)
            release_rows=[x for x in (recording.get("releases") or []) if isinstance(x,dict) and x.get("title")]
            release_rows.append({"id":release.get("id"),"title":release.get("title"),"date":release_date})
            release_unique={}
            for row in release_rows:
                key=row.get("id") or (row.get("title"),row.get("date"))
                if key not in release_unique:
                    release_unique[key]=row
            release_rows=sorted(release_unique.values(),key=lambda x:x.get("date") or "9999")
            release_dates=[x.get("date") for x in release_rows if x.get("date")]
            all_dates=[x for x in [first_album_date]+release_dates if x]
            earliest_date=min(all_dates) if all_dates else None
            primary_rows=[x for x in release_rows if x.get("date")==earliest_date]
            primary_release=primary_rows[0] if primary_rows else {"id":release.get("id"),"title":release.get("title")}
            composition_key, variant = normalize_song_title(title)
            track = {
                "title":title,"position":pos,"disc_number":disc_no,"composition_key":composition_key,"variant":variant,
                "artist":artist,"artist_credits":artist_credits,
                "recording_mbid":rec.get("id"),"duration_ms":int(duration) if duration else None,
                "primary_release_title":primary_release.get("title") or release.get("title"),"primary_release_id":primary_release.get("id"),"earliest_release_year":earliest_date[:4] if earliest_date else None,
                "recording_date":recording_date_from_relations(rec) or recording_date_from_relations(recording) or "not found yet","composer":composers,"lyricist":lyricists,
                "personnel":performers,"isrcs":isrcs,"spotify_track_id":spotify_id,
                "release_appearances":[{"title":x.get("title"),"date":x.get("date"),"release_mbid":x.get("id"),"release_id":x.get("id")} for x in release_rows],
                "sources":[{"field":"title","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}'}]
            }
            track["sources"].extend([
                {"field":"artist","source":"MusicBrainz","url":f'https://musicbrainz.org/release/{release.get("id")}','locator':"track artist credit"},
                {"field":"primary_release_title","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}','locator':"earliest linked release"},
                {"field":"earliest_release_year","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}','locator':"earliest linked release date"},
                {"field":"duration_ms","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}','locator':"recording length"}
            ])
            if performers:
                track["sources"].append({"field":"personnel","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}','locator':"performer and instrument relationships"})
            if composers:
                track["sources"].append({"field":"composer","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}','locator':"linked work composer relationships"})
            if lyricists:
                track["sources"].append({"field":"lyricist","source":"MusicBrainz","url":f'https://musicbrainz.org/recording/{rec.get("id")}','locator':"linked work lyricist relationships"})
            if rec.get("id"):
                track["sources"].append({"field":"recording_identity","source":"MusicBrainz","id":rec["id"]})
            # Persist this recording before optional person lookups. A slow
            # artist/Wikidata request must never prevent the recording checkpoint.
            report["tracks"].append(track)
            if rec.get("id"):
                completed_recordings.add(str(rec["id"]))
            for field in ("title","artist","earliest_release_year","composer","duration_ms","personnel","spotify_track_id"):
                value = track.get(field)
                good = bool(value) and (field != "duration_ms" or int(value)>0) and (field != "spotify_track_id" or bool(SPOTIFY_ID_RE.fullmatch(str(value))))
                if not good:
                    report["missing"].append({"track":title,"field":field,"reason":"not found in MusicBrainz first pass"})
            print(f"[stage:recording_metadata] Saved {len(report['tracks'])} recording rows", flush=True)
            if checkpoint:
                checkpoint.save(report, "recording_metadata", people_cache)
    if not report.get("original_track_count"):
        report["original_track_count"]=sum(1 for track in report["tracks"] if not track.get("is_bonus"))
    group_id=(release.get("release-group") or {}).get("id") or album.get("musicbrainz_release_group_id")
    if checkpoint and checkpoint.is_stage_complete("edition_history"):
        print("[checkpoint] Reusing completed edition-history stage", flush=True)
    else:
        if group_id:
            from scripts.rebuild_editions import discover_release_history
            original_info=report.get("original_release") or {}
            history=discover_release_history(mb,group_id,original_info.get("id") or release.get("id"),report["tracks"],original_info.get("date") or release_date,album["title"],album_artist,album.get("edition_release_ids",[]),album.get("excluded_medium_titles",[]))
            report["release_history"]={"release_count":history["release_count"],"qualifying_release_count":history["qualifying_release_count"],
                "curated_edition_ids":history["curated_edition_ids"],"bonus_track_candidates":history["bonus_track_candidates"],"duplicate_candidates":history["duplicate_candidates"],"excluded_candidates":history["excluded_candidates"]}
            for track in report["tracks"]:
                appearances=track["release_appearances"]+history["appearances"].get(track.get("recording_mbid"),[])
                unique_appearances={}
                for appearance in appearances:
                    key=appearance.get("release_mbid") or appearance.get("release_id") or (appearance.get("title"),appearance.get("date"))
                    if key not in unique_appearances:
                        unique_appearances[key]=appearance
                track["release_appearances"]=sorted(unique_appearances.values(),key=lambda x:x.get("date") or "9999")
            apply_track_variant_overrides(history,album,report)
            for candidate in history["bonus_track_candidates"]:
                try:
                    report["tracks"].append(research_bonus_track(candidate,album,mb,people_cache))
                except Exception as exc:
                    report["attempts"].append(source_record("MusicBrainz","bonus_track_metadata","unavailable",note=f'{candidate.get("title")}: {exc}'))
            merged_duplicates,unresolved_duplicates=resolve_duplicate_candidates(history["duplicate_candidates"],report["tracks"],mb)
            report["release_history"]["merged_duplicate_candidates"]=merged_duplicates
            report["release_history"]["duplicate_candidates"]=unresolved_duplicates
            report["release_history"]["bonus_track_candidates"]=history["bonus_track_candidates"]
        else:
            report["release_history"]={"release_count":0,"curated_edition_ids":[],"bonus_track_candidates":[],"duplicate_candidates":[]}
    print(f"[stage:edition_history] Completed; {len(report.get('tracks', []))} recording rows", flush=True)
    if checkpoint:
        checkpoint.save(report, "edition_history", people_cache, stage_complete=True)
    if checkpoint and checkpoint.is_stage_complete("secondary_enrichment"):
        print("[checkpoint] Reusing completed secondary-source enrichment", flush=True)
    else:
        from scripts.rebuild_sources import enrich_missing
        print("[stage:secondary_enrichment] Starting Discogs/Wikipedia/official-source enrichment", flush=True)
        report = enrich_missing(album, report)
        if checkpoint:
            checkpoint.save(report, "secondary_enrichment", people_cache, stage_complete=True)
    apply_recording_date_overrides(album, report)
    apply_credit_overrides(album, report)
    if checkpoint and checkpoint.is_stage_complete("person_enrichment"):
        print("[checkpoint] Reusing completed person-enrichment stage", flush=True)
    else:
        for track in report["tracks"]:
            for person in track.get("personnel",[]) + track.get("composer",[]) + track.get("lyricist",[]):
                if norm(person.get("name","")) in {"traditional","anonymous","unknown"}:
                    continue
                print(f"[stage:person_enrichment] Resolving {person['name']}", flush=True)
                dates=person_dates(person["name"],person.get("mbid"),people_cache,mb)
                person.update({"birth_year":dates.get("birth_year"),"death_year":dates.get("death_year"),
                               "wikidata_id":dates.get("wikidata_id")})
                # Preserve an explicitly source-backed life-date override when Wikidata
                # has no unambiguous date for a musician.
                if dates.get("life_dates"):
                    person["life_dates"]=dates["life_dates"]
                if checkpoint:
                    checkpoint.save(report,"person_enrichment",people_cache)
    print(f"[stage:person_enrichment] Complete; {len(report.get('tracks', []))} recordings", flush=True)
    # Some later-edition alternate takes have no take-specific performer credits
    # in MusicBrainz or the cited release notes. Leave personnel unset rather than
    # copying an unverified lineup from the original take; record that decision.
    for track in report["tracks"]:
        variant=str(track.get("variant") or "").casefold()
        uncredited_variant=(variant in UNATTRIBUTED_VARIANTS or variant.startswith("take ")
                            or variant.startswith("vocal overdub"))
        if track.get("is_bonus") and uncredited_variant and not track.get("personnel"):
            track["personnel_status"]="not_separately_credited"
            track["personnel_note"]="No take-specific performer/instrument credits were found in the consulted release/recording records; personnel deliberately left unassigned."
            track.setdefault("sources",[]).append({
                "field":"personnel","source":"MusicBrainz release/recording records",
                "url":f'https://musicbrainz.org/release/{track.get("bonus_release_id")}',
                "locator":"No take-specific performer credits found; no lineup inferred"})
            report["missing"]=[item for item in report.get("missing",[]) if not (
                item.get("field")=="personnel" and item.get("track")==track.get("title"))]
        elif track.get("personnel"):
            track["personnel_status"]="credited"
    if checkpoint:
        checkpoint.save(report, "person_enrichment", people_cache, stage_complete=True)
    if os.getenv("ATLAS_SKIP_SPOTIFY_LOOKUPS", "").casefold() in {"1", "true", "yes", "on"}:
        # Legacy reports may contain stale Spotify gaps from earlier strict runs.
        # Spotify is optional now, so those gaps must not suppress publication.
        report["missing"] = [
            item for item in report.get("missing", [])
            if item.get("field") != "spotify_track_id"
        ]
    spotify_identity_gaps=spotify_matching_metadata_gaps(report["missing"])
    if os.getenv("ATLAS_SKIP_SPOTIFY_LOOKUPS", "").casefold() in {"1", "true", "yes", "on"}:
        report["attempts"].append(source_record(
            "Spotify matching", "spotify_track_id",
            "not searched because Spotify identifiers are optional",
            None,
            "Existing Spotify IDs are retained; no new Spotify lookups were made."
        ))
        for track in report.get("tracks", []):
            if not track.get("spotify_track_id"):
                track["spotify_search"] = {
                    "strategy": "skipped_optional",
                    "status": "not_run",
                    "reason": "Spotify IDs are optional for Atlas publication."
                }
        apply_lyricist_status_overrides(album, report)
        if checkpoint:
            checkpoint.save(report, "spotify_matching", people_cache, stage_complete=True)
    else:
        if checkpoint and checkpoint.is_stage_complete("spotify_matching") and spotify_stage_is_complete(report):
            print("[checkpoint] Reusing completed Spotify matching stage", flush=True)
        else:
            if not spotify_identity_gaps and any(not t.get("spotify_track_id") for t in report["tracks"]):
                print("[stage:spotify_matching] Starting album embed and API matching", flush=True)
                if checkpoint:
                    checkpoint.save(report,"spotify_matching",people_cache)
                spotify_embeds={}
                # Fetch first-appearance, alternate-edition, and curated release embeds.
                release_ids=spotify_release_ids_for_album(report,album,release.get("id"))
                for release_id in release_ids:
                    try:
                        print(f"[stage:spotify_matching] Checking MusicBrainz release embed {release_id}",flush=True)
                        release_obj=release if release_id==release.get("id") else mb.release(release_id)
                        album_spotify_id=spotify_album_id_for_release(release_obj,album,release_id,release.get("id"))
                        if not album_spotify_id:
                            report["attempts"].append(source_record("MusicBrainz URL relationships","spotify_track_id","no Spotify album URL relationship",f"https://musicbrainz.org/release/{release_id}"))
                            continue
                        candidates=fetch_spotify_album(album_spotify_id)
                        spotify_embeds[release_id]=candidates
                        report["attempts"].append(source_record("Spotify album embed","spotify_track_id","album embed retrieved",f"https://open.spotify.com/album/{album_spotify_id}",f"{len(candidates)} embedded tracks from MusicBrainz release {release_id}"))
                    except Exception as exc:
                        report["attempts"].append(source_record("Spotify album embed","spotify_track_id","unavailable",f"https://musicbrainz.org/release/{release_id}",str(exc)))
                bonus_by_id={x.get("recording_mbid"):x for x in (report.get("release_history") or {}).get("bonus_track_candidates",[])}
                for track in report["tracks"]:
                    if track.get("spotify_track_id"):
                        continue
                    print(f"[stage:spotify_matching] Resolving Spotify ID for {track.get('title')}",flush=True)
                    if track.get("is_bonus"):
                        candidate=bonus_by_id.get(track.get("recording_mbid"),{})
                        appearances=sorted(candidate.get("release_appearances",[]),key=lambda x:x.get("date") or "9999")
                        for appearance in appearances:
                            embed=spotify_embeds.get(appearance.get("release_id"))
                            if not embed:
                                continue
                            track["spotify_track_id"]=match_spotify_album_track(track,embed,int(appearance.get("spotify_position") or track.get("position") or 1),album.get("artist"))
                            if track.get("spotify_track_id"):
                                track.setdefault("sources",[]).append({"field":"spotify_track_id","source":"Spotify album embed","url":f'https://open.spotify.com/track/{track["spotify_track_id"]}',"locator":f'edition release {appearance.get("release_id")}, position {appearance.get("spotify_position")}'})
                                break
                    else:
                        appearances=[{"release_id":release.get("id"),"spotify_position":track.get("position")}]
                        appearances.extend(sorted(track.get("release_appearances",[]),key=lambda x:x.get("date") or "9999")[:2])
                        curated_ids=set(album.get("edition_release_ids",[]))
                        appearances.extend(x for x in track.get("release_appearances",[])
                            if x.get("release_id") in curated_ids)
                        # The curated edition list has already been checked against the original
                        # programme order. If a MusicBrainz appearance row is absent, its original
                        # track position is still a safe Spotify-embed fallback for these editions.
                        appearances.extend({"release_id":release_id,"spotify_position":track.get("position")}
                            for release_id in curated_ids)
                        for appearance in appearances:
                            embed=spotify_embeds.get(appearance.get("release_id"))
                            if not embed:
                                continue
                            track["spotify_track_id"]=match_spotify_album_track(
                                track,embed,int(appearance.get("spotify_position") or track.get("position") or 1),album.get("artist"))
                            if track.get("spotify_track_id"):
                                track.setdefault("sources",[]).append({"field":"spotify_track_id","source":"Spotify album embed",
                                    "url":f'https://open.spotify.com/track/{track["spotify_track_id"]}',
                                    "locator":f'release {appearance.get("release_id")}, position {appearance.get("spotify_position")}'})
                                break
                    if checkpoint:
                        checkpoint.save(report,"spotify_matching",people_cache)
                    print(f"[stage:spotify_matching] Finished {track.get('title')}: {'matched' if track.get('spotify_track_id') else 'unmatched'}",flush=True)
            elif spotify_identity_gaps:
                report["attempts"].append(source_record("Spotify album embed","spotify_track_id","not searched because Spotify identity metadata is incomplete"))
            # Tier 2b: if MusicBrainz relationships and known-release embeds did not
            # resolve every track, search once for the exact Spotify album, then fetch
            # its tracklist in one paginated API request. Keep the existing embed path
            # ahead of this and per-track hierarchical search behind it.
            unresolved_after_embeds = [t for t in report["tracks"] if not t.get("spotify_track_id")]
            spotify_batch_rate_limited = False
            if unresolved_after_embeds and not spotify_identity_gaps:
                try:
                    token = spotify_token()
                    spotify_album, album_diagnostics = spotify_search_album(
                        album["title"], album_artist, len([t for t in report["tracks"] if not t.get("is_bonus")]), token)
                    report["attempts"].append(source_record(
                        "Spotify Web API album search", "spotify_track_id",
                        album_diagnostics.get("status", "no_match"),
                        "https://api.spotify.com/v1/search",
                        json.dumps(album_diagnostics, ensure_ascii=False)))
                    if spotify_album:
                        spotify_album_id_value = spotify_album["id"]
                        album_tracks = fetch_spotify_album_api(spotify_album_id_value, token)
                        matched = apply_spotify_album_tracklist(
                            unresolved_after_embeds, album_tracks, album_artist)
                        report["attempts"].append(source_record(
                            "Spotify Web API album tracklist", "spotify_track_id",
                            f"retrieved {len(album_tracks)} tracks; matched {len(matched)}",
                            f"https://open.spotify.com/album/{spotify_album_id_value}",
                            json.dumps({"matched": matched, "album_track_count": len(album_tracks)}, ensure_ascii=False)))
                except Exception as exc:
                    response = getattr(exc, "response", None)
                    spotify_batch_rate_limited = bool(response is not None and response.status_code == 429)
                    report["attempts"].append(source_record(
                        "Spotify Web API album lookup", "spotify_track_id", "rate_limited" if spotify_batch_rate_limited else "unavailable",
                        "https://api.spotify.com/v1/search", f"{type(exc).__name__}: {exc}"))
    
            # Tier 3: Spotify Web API search. This is deliberately lazy: only request
            # an API token after MusicBrainz relations and release embeds failed.
            unresolved_spotify = ([t for t in report["tracks"] if not t.get("spotify_track_id")]
                                  if not spotify_identity_gaps else [])
            if unresolved_spotify and spotify_batch_rate_limited:
                for track in unresolved_spotify:
                    track["spotify_search"] = {"strategy": "hierarchical", "status": "not_run",
                        "reason": "Spotify album lookup exhausted retries after HTTP 429; per-track requests deferred to avoid further rate limiting"}
            elif unresolved_spotify:
                try:
                    token = spotify_token()
                    for track in unresolved_spotify:
                        try:
                            spotify_id, diagnostics = spotify_search_hierarchical(track, token)
                            track["spotify_search"] = diagnostics
                            report["attempts"].append(source_record(
                                "Spotify Web API search", "spotify_track_id",
                                diagnostics.get("status", "no_match"),
                                "https://api.spotify.com/v1/search",
                                json.dumps(diagnostics, ensure_ascii=False)))
                            if spotify_id:
                                track["spotify_track_id"] = spotify_id
                                track.setdefault("sources", []).append({
                                    "field": "spotify_track_id", "source": "Spotify Web API search",
                                    "url": f"https://open.spotify.com/track/{spotify_id}",
                                    "locator": f"hierarchical search tier: {diagnostics.get('matched_tier')}"})
                        except Exception as exc:
                            track["spotify_search"] = {"strategy": "hierarchical", "status": "search_error",
                                "error": f"{type(exc).__name__}: {exc}"}
                            report["attempts"].append(source_record(
                                "Spotify Web API search", "spotify_track_id", "unavailable",
                                "https://api.spotify.com/v1/search", f"{type(exc).__name__}: {exc}"))
                            # A persistent 429/service failure is shared by the API
                            # client. Stop issuing requests, but explicitly mark every
                            # remaining track so the report never implies it was searched.
                            remaining = unresolved_spotify[unresolved_spotify.index(track) + 1:]
                            for skipped in remaining:
                                skipped["spotify_search"] = {"strategy": "hierarchical", "status": "not_run",
                                    "reason": "Spotify API unavailable after prior track search failure"}
                            break
                except Exception as exc:
                    report["attempts"].append(source_record(
                        "Spotify Web API", "spotify_track_id", "unavailable",
                        "https://accounts.spotify.com/api/token", f"{type(exc).__name__}: {exc}"))
                    for track in unresolved_spotify:
                        track["spotify_search"] = {"strategy": "hierarchical", "status": "not_run",
                            "reason": f"Spotify API authentication unavailable: {type(exc).__name__}: {exc}"}
    
            # Tier 4: optional cross-catalogue ISRC/MBID resolvers. These providers
            # can return Spotify IDs even while Spotify's own API is quota-limited.
            # Their IDs are accepted only after the adapter verifies title, artist,
            # ISRC (when present), and duration; MBID-only links remain review leads.
            unresolved_external = [t for t in report["tracks"] if not t.get("spotify_track_id") and t.get("title") and t.get("artist") and t.get("duration_ms") is not None]
            if unresolved_external:
                try:
                    from scripts.spotify_external_match import external_spotify_candidates
                    for track in unresolved_external:
                        diagnostics = external_spotify_candidates(track)
                        track["spotify_external_matches"] = diagnostics
                        for result in diagnostics:
                            outcome = result.get("status", "unknown")
                            report["attempts"].append(source_record(
                                f"Spotify cross-catalogue {result.get('provider', 'provider')}",
                                "spotify_track_id", outcome,
                                "https://api.sonovault.now/v1/tracks/links"
                                if result.get("provider") == "sonovault"
                                else "https://api.musicfetch.io/isrc",
                                json.dumps(result, ensure_ascii=False)))
                            candidate_id = result.get("spotify_track_id")
                            if candidate_id and SPOTIFY_ID_RE.fullmatch(str(candidate_id)):
                                track["spotify_track_id"] = candidate_id
                                track.setdefault("sources", []).append({
                                    "field": "spotify_track_id",
                                    "source": f"Verified {result.get('provider')} cross-catalogue match",
                                    "url": f"https://open.spotify.com/track/{candidate_id}",
                                    "locator": result.get("lookup", {}).get("identity_reason", "Provider identity verified"),
                                })
                                break
                        if checkpoint:
                            checkpoint.save(report, "spotify_matching", people_cache)
                except Exception as exc:
                    report["attempts"].append(source_record(
                        "Spotify cross-catalogue providers", "spotify_track_id", "unavailable",
                        "https://api.sonovault.now/v1/tracks/links",
                        f"{type(exc).__name__}: {exc}"))
    
            # Tier 5: independent Spotify public-web search. This deliberately runs
            # even after the Web API quota is exhausted: the public player search is a
            # separate metadata surface and may still return verifiable track objects.
            # It uses the same strict identity rules and never accepts an ambiguous
            # candidate or a candidate whose exposed ISRC conflicts with MusicBrainz.
            unresolved_public = [t for t in report["tracks"] if not t.get("spotify_track_id") and t.get("title") and t.get("artist") and t.get("duration_ms") is not None]
            if unresolved_public:
                try:
                    from scripts.spotify_public_match import (
                        PublicSearchDeferred, public_search_candidates,
                        select_public_candidate,
                    )
                    public_session = requests.Session()
                    public_session.headers.update({
                        "User-Agent": UA,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.9",
                    })
                    for index, track in enumerate(unresolved_public):
                        try:
                            candidates, queries, incomplete = public_search_candidates(
                                public_session, track, pause=0.15)
                            if incomplete:
                                outcome, track_id, note = "incomplete_search", None, (
                                    "Spotify public search returned a truncated candidate window; no ID assigned.")
                            else:
                                track_id, outcome, note = select_public_candidate(track, candidates)
                            diagnostics = {
                                "strategy": "spotify_public_search",
                                "status": outcome,
                                "queries": queries,
                                "candidate_count": len(candidates),
                                "note": note,
                            }
                            track["spotify_public_search"] = diagnostics
                            report["attempts"].append(source_record(
                                "Spotify public web search", "spotify_track_id", outcome,
                                "https://open.spotify.com/search/",
                                json.dumps(diagnostics, ensure_ascii=False)))
                            if track_id and SPOTIFY_ID_RE.fullmatch(str(track_id)):
                                track["spotify_track_id"] = track_id
                                track.setdefault("sources", []).append({
                                    "field": "spotify_track_id",
                                    "source": "Spotify public web search",
                                    "url": f"https://open.spotify.com/track/{track_id}",
                                    "locator": "Unique strict title/artist/duration match from Spotify public search",
                                })
                        except PublicSearchDeferred as exc:
                            track["spotify_public_search"] = {
                                "strategy": "spotify_public_search",
                                "status": "deferred",
                                "reason": str(exc),
                            }
                            report["attempts"].append(source_record(
                                "Spotify public web search", "spotify_track_id", "deferred",
                                "https://open.spotify.com/search/", str(exc)))
                            for skipped in unresolved_public[index + 1:]:
                                skipped["spotify_public_search"] = {
                                    "strategy": "spotify_public_search",
                                    "status": "not_run",
                                    "reason": "Spotify public search was rate-limited on a prior track",
                                }
                            break
                        except Exception as exc:
                            track["spotify_public_search"] = {
                                "strategy": "spotify_public_search",
                                "status": "unavailable",
                                "error": f"{type(exc).__name__}: {exc}",
                            }
                            report["attempts"].append(source_record(
                                "Spotify public web search", "spotify_track_id", "unavailable",
                                "https://open.spotify.com/search/",
                                f"{type(exc).__name__}: {exc}"))
                        if checkpoint:
                            checkpoint.save(report, "spotify_matching", people_cache)
                except Exception as exc:
                    report["attempts"].append(source_record(
                        "Spotify public web search", "spotify_track_id", "unavailable",
                        "https://open.spotify.com/search/",
                        f"{type(exc).__name__}: {exc}"))
    
            if not spotify_identity_gaps:
                for override in album.get("spotify_track_id_overrides",[]):
                    track=next((x for x in report["tracks"] if x.get("recording_mbid")==override.get("recording_mbid")),None)
                    spotify_id=str(override.get("spotify_track_id") or "")
                    if track and not track.get("spotify_track_id") and SPOTIFY_ID_RE.fullmatch(spotify_id):
                        track["spotify_track_id"]=spotify_id
                        track.setdefault("sources",[]).append({"field":"spotify_track_id","source":"Spotify track page",
                            "url":override.get("source_url") or f"https://open.spotify.com/track/{spotify_id}",
                            "locator":override.get("source_locator") or "Track identity matched against title, artist, duration and recording metadata"})
                        report["attempts"].append(source_record("Spotify track page","spotify_track_id","matched by source-backed fallback",
                            override.get("source_url") or f"https://open.spotify.com/track/{spotify_id}",override.get("source_locator")))
        valid_spotify_titles={norm(track.get("title","")) for track in report["tracks"]
            if SPOTIFY_ID_RE.fullmatch(str(track.get("spotify_track_id") or ""))}
        report["spotify_missing"]=[{"track":track.get("title"),"field":"spotify_track_id","reason":"not found; optional metadata only"}
            for track in report["tracks"] if not SPOTIFY_ID_RE.fullmatch(str(track.get("spotify_track_id") or ""))]
        apply_lyricist_status_overrides(album, report)
        report["research_finished"] = datetime.now(timezone.utc).isoformat()
        report["publication_ready"] = report["publication_ready"]
        print(f"[stage:spotify_matching] Complete; {sum(bool(t.get('spotify_track_id')) for t in report['tracks'])}/{len(report['tracks'])} tracks matched", flush=True)
        if checkpoint:
            checkpoint.save(report, "spotify_matching", people_cache, stage_complete=spotify_stage_is_complete(report))
    return report


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--album-id",required=True)
    parser.add_argument("--queue",default="data/rebuild/queue.json")
    parser.add_argument("--output-dir",default="data/rebuild/research")
    parser.add_argument("--people-cache",default="data/rebuild/people.json")
    parser.add_argument("--no-resume",action="store_true",help="Ignore saved checkpoints and start research from scratch")
    args=parser.parse_args()
    queue=json.loads((ROOT/args.queue).read_text(encoding="utf-8"))
    album=next((x for x in queue["albums"] if x["id"]==args.album_id),None)
    if not album:
        raise SystemExit(f"Unknown album id: {args.album_id}")
    cache_path=ROOT/args.people_cache
    cache=json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {"version":1,"people":{}}
    from scripts.research_checkpoint import ResearchCheckpoint
    checkpoint=ResearchCheckpoint(album,ROOT,enabled=not args.no_resume)
    try:
        report=research_album(album,cache.setdefault("people",{}),checkpoint=checkpoint)
        checkpoint.mark_complete(report,cache.setdefault("people",{}))
    except Exception as exc:
        report=checkpoint.load_report() or {"album":album,"tracks":[],"attempts":[],"missing":[]}
        report.setdefault("missing",[]).append({"field":"research_stage","reason":str(exc)})
        report["last_error"]=str(exc)
        report["traceback"]=traceback.format_exc()
        checkpoint.save(report,"failed_or_interrupted",cache.setdefault("people",{}),status="interrupted")
    out=ROOT/args.output_dir
    out.mkdir(parents=True,exist_ok=True)
    (out/f'{args.album_id}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    cache_path.parent.mkdir(parents=True,exist_ok=True)
    cache_path.write_text(json.dumps(cache,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"album":album["title"],"tracks":len(report.get("tracks",[])),"missing":report.get("missing",[]),"publication_ready_musicbrainz_only":report.get("publication_ready_musicbrainz_only")},ensure_ascii=False,indent=2))
    return 0 if report.get("tracks") else 1

if __name__=="__main__":
    sys.exit(main())
