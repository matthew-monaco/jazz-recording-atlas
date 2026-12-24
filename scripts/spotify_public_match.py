#!/usr/bin/env python3
"""Find Spotify track IDs through Spotify's public web search and verify metadata.

This is a no-credential fallback for the Web API's account quota. It only accepts
matches supported by Spotify's own public search result metadata. A candidate
must agree on normalized title and artist, and duration must be within 12 seconds
when Spotify exposes it. Ambiguous ties are rejected rather than guessed.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote
from email.utils import parsedate_to_datetime

import requests

try:
    from scripts.rebuild_album import spotify_search_query_tiers, spotify_candidate_identity
except ModuleNotFoundError as exc:
    if exc.name != "scripts":
        raise
    from rebuild_album import spotify_search_query_tiers, spotify_candidate_identity

ROOT = Path(__file__).resolve().parents[1]
SEARCH_URL = "https://open.spotify.com/search/"
TRACK_ID = re.compile(r"^[A-Za-z0-9]{22}$")


def norm(value: str) -> str:
    import unicodedata
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value))


class Scripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_script = False
        self.parts: list[str] = []
        self.current: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self.in_script = True
            self.current = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self.in_script:
            self.parts.append("".join(self.current))
            self.in_script = False

    def handle_data(self, data: str) -> None:
        if self.in_script:
            self.current.append(data)


def objects(value: Any):
    if isinstance(value, dict):
        if (
            value.get("type") == "track"
            and isinstance(value.get("id"), str)
            and TRACK_ID.fullmatch(value["id"])
            and isinstance(value.get("name"), str)
        ):
            yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def parse_candidates(html: str) -> list[dict[str, Any]]:
    parser = Scripts()
    parser.feed(html)
    found: dict[str, dict[str, Any]] = {}
    for script in parser.parts:
        if not script.strip():
            continue
        try:
            parsed = json.loads(script)
        except (ValueError, TypeError):
            continue
        for candidate in objects(parsed):
            found[candidate["id"]] = candidate
    # Some public-page builds serialize track objects without a top-level type.
    # Only retain objects that still expose the complete title/artist identity.
    if not found:
        for match in re.finditer(r'"uri"\s*:\s*"spotify:track:([A-Za-z0-9]{22})"', html):
            track_id = match.group(1)
            start, end = max(0, match.start() - 2500), min(len(html), match.end() + 2500)
            window = html[start:end]
            title = re.search(r'"name"\s*:\s*"([^"]+)"', window)
            artist = re.search(r'"artists"\s*:\s*\[.*?"name"\s*:\s*"([^"]+)"', window)
            duration = re.search(r'"duration_ms"\s*:\s*(\d+)', window)
            if title and artist:
                found[track_id] = {
                    "id": track_id, "name": title.group(1),
                    "artists": [{"name": artist.group(1)}],
                    "duration_ms": int(duration.group(1)) if duration else None,
                }
    return list(found.values())


class PublicSearchDeferred(RuntimeError):
    pass


def retry_after_seconds(value: str | None, fallback: float) -> float:
    if value:
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return max(0.0, fallback)


def public_search_candidates(session: requests.Session, track: dict[str, Any],
                             pause: float = 0.0) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Run shared ISRC/title/artist tiers and aggregate candidate IDs across pages."""
    found, queries = {}, []
    # Cap public search at five targeted queries per recording.
    for tier, query in spotify_search_query_tiers(track)[:5]:
        url = SEARCH_URL + quote(query, safe="")
        response = None
        for attempt in range(2):
            try:
                response = session.get(url, timeout=15)
            except requests.RequestException:
                if attempt == 0:
                    time.sleep(1)
                    continue
                raise
            if response.status_code == 403 or response.status_code in (500, 502, 503, 504):
                if attempt == 0:
                    time.sleep(1)
                    continue
                response.raise_for_status()
            if response.status_code == 429:
                delay = retry_after_seconds(response.headers.get("Retry-After"), 2)
                if attempt == 0 and delay <= 4:
                    time.sleep(delay)
                    continue
                raise PublicSearchDeferred(f"Spotify public search rate-limited; retry-after={delay:g}s; moving to independent providers.")
            response.raise_for_status()
            break
        if response is None:
            raise PublicSearchDeferred("Spotify public search request did not return a response.")
        candidates = parse_candidates(response.text)
        queries.append(tier + ":" + query)
        if len(candidates) >= 50:
            return list(found.values()) + candidates, queries, True
        for candidate in candidates:
            found[candidate["id"]] = candidate
        if pause:
            time.sleep(pause)
    return list(found.values()), queries, False


def select_public_candidate(track: dict[str, Any],
                            candidates: list[dict[str, Any]]) -> tuple[str | None, str, str]:
    """Assign only one strict recording match; an unexposed ISRC stays review-only."""
    accepted, isrc_unverified = [], False
    wanted_isrcs = {str(x).upper() for x in (track.get("isrcs") or [])}
    for candidate in candidates:
        ok, _, evidence = spotify_candidate_identity(track, candidate)
        if not ok:
            continue
        if wanted_isrcs:
            candidate_isrc = str((candidate.get("external_ids") or {}).get("isrc") or "").upper()
            if candidate_isrc not in wanted_isrcs:
                isrc_unverified = True
                continue
        accepted.append(candidate)
    unique = {x.get("id"): x for x in accepted if x.get("id")}
    if len(unique) == 1:
        return next(iter(unique)), "matched", "Unique strict title/variant/artist/duration match."
    if len(unique) > 1:
        return None, "needs_review", "Multiple Spotify recordings passed strict identity checks; ambiguous."
    if isrc_unverified:
        return None, "needs_review", "Recording metadata aligns, but Spotify did not expose a matching ISRC."
    return None, "not_found", "No Spotify candidate passed strict recording identity checks."


def candidate_score(row: sqlite3.Row, item: dict[str, Any]) -> tuple[float, bool]:
    title = norm(row["canonical_title"])
    got_title = norm(str(item.get("name") or ""))
    artists = [norm(x.strip()) for x in (row["artist_names"] or "").split(",") if x.strip()]
    got_artists = [norm(str(x.get("name") or "")) for x in item.get("artists", [])]
    title_exact = title == got_title
    artist_exact = bool(artists and got_artists and any(
        wanted == actual or wanted in actual or actual in wanted
        for wanted in artists for actual in got_artists
    ))
    duration = row["duration_ms"]
    candidate_duration = item.get("duration_ms")
    duration_ok = (
        duration is None or candidate_duration is None
        or abs(int(duration) - int(candidate_duration)) <= 12000
    )
    return (0.50 * title_exact + 0.35 * artist_exact + 0.15 * duration_ok), title_exact and artist_exact and duration_ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default="data/pilot-spotify.sqlite3")
    ap.add_argument("--cache", default="data/spotify-matches.json")
    ap.add_argument("--pause", type=float, default=1.1)
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    has_identifier_table = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recording_identifier_observation'"
    ).fetchone() is not None
    isrc_column = (
        "(SELECT GROUP_CONCAT(DISTINCT external_id) FROM recording_identifier_observation "
        "WHERE recording_id=r.id AND namespace='isrc') AS isrcs"
        if has_identifier_table else "NULL AS isrcs"
    )
    rows = db.execute(f"""
        SELECT r.id,r.canonical_title,r.duration_ms,
               GROUP_CONCAT(DISTINCT rac.credited_name) AS artist_names,
               {isrc_column}
        FROM recording r LEFT JOIN recording_artist_credit rac ON rac.recording_id=r.id
        GROUP BY r.id ORDER BY r.canonical_title COLLATE NOCASE
    """).fetchall()

    cache_path = Path(args.cache)
    payload = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {"schemaVersion": 1, "matches": {}}
    matches = payload.setdefault("matches", {})
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (compatible; JazzRecordingAtlas/0.3; +https://github.com/matthew-monaco/jazz-recording-atlas)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })

    accepted = rejected = errors = 0
    for row in rows:
        old = matches.get(row["id"], {})
        if old.get("status") == "matched" and old.get("trackId"):
            continue
        artists = [x.strip() for x in (row["artist_names"] or "").split(",") if x.strip()]
        isrcs = [x.strip().upper() for x in (row["isrcs"] or "").split(",") if x.strip()] if "isrcs" in row.keys() else []
        track = {"title":row["canonical_title"],"artist":artists[0] if artists else "",
                 "artist_credits":[{"name":x} for x in artists],
                 "duration_ms":row["duration_ms"],"isrcs":isrcs}
        try:
            candidates, queries, incomplete = public_search_candidates(session,track,args.pause)
            now = datetime.now(timezone.utc).isoformat()
            if incomplete:
                status, track_id, note = "needs_review", None, "Spotify public search returned a truncated candidate window; no ID assigned."
            else:
                track_id, status, note = select_public_candidate(track,candidates)
            if status == "matched" and track_id:
                matches[row["id"]] = {
                    "status":"matched","trackId":track_id,"uri":f"spotify:track:{track_id}",
                    "url":f"https://open.spotify.com/track/{track_id}",
                    "score":1.0,"matchedAt":now,"query":"Spotify public web search: " + " | ".join(queries),
                    "notes":note,
                }
                accepted += 1
            else:
                rejected += 1
                matches[row["id"]] = {
                    "status":status,"matchedAt":now,
                    "query":"Spotify public web search: " + " | ".join(queries),
                    "notes":note,
                }
        except PublicSearchDeferred as exc:
            errors += 1
            print(f"Spotify public search paused for {row['canonical_title']}: {exc}")
            break
        except requests.RequestException as exc:
            errors += 1
            print(f"Search request failed for {row['canonical_title']}: {exc}")
        payload["updatedAt"] = datetime.now(timezone.utc).isoformat()
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "tracks": len(rows), "publicSearchAccepted": accepted,
        "publicSearchRejected": rejected, "requestErrors": errors,
        "matchedTotal": sum(1 for x in matches.values() if x.get("status") == "matched"),
    }, indent=2))
    db.close()


if __name__ == "__main__":
    main()
