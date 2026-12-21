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

import requests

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
        for match in re.finditer(r'"uri"\\s*:\\s*"spotify:track:([A-Za-z0-9]{22})"', html):
            track_id = match.group(1)
            start, end = max(0, match.start() - 2500), min(len(html), match.end() + 2500)
            window = html[start:end]
            title = re.search(r'"name"\\s*:\\s*"([^"]+)"', window)
            artist = re.search(r'"artists"\\s*:\\s*\\[.*?"name"\\s*:\\s*"([^"]+)"', window)
            duration = re.search(r'"duration_ms"\\s*:\\s*(\\d+)', window)
            if title and artist:
                found[track_id] = {
                    "id": track_id, "name": title.group(1),
                    "artists": [{"name": artist.group(1)}],
                    "duration_ms": int(duration.group(1)) if duration else None,
                }
    return list(found.values())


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
    rows = db.execute("""
        SELECT r.id,r.canonical_title,r.duration_ms,
               GROUP_CONCAT(DISTINCT rac.credited_name) AS artist_names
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
        query = f'{row["canonical_title"]} {row["artist_names"] or ""}'
        try:
            response = session.get(SEARCH_URL + quote(query), timeout=35)
            response.raise_for_status()
            candidates = parse_candidates(response.text)
            scored = sorted(
                ((candidate_score(row, item), item) for item in candidates),
                key=lambda pair: pair[0][0], reverse=True,
            )
            now = datetime.now(timezone.utc).isoformat()
            if scored:
                (score, exact), best = scored[0]
                second = scored[1][0][0] if len(scored) > 1 else 0.0
                if exact and score >= 0.99 and score - second >= 0.10:
                    track_id = best["id"]
                    matches[row["id"]] = {
                        "status": "matched", "trackId": track_id,
                        "uri": f"spotify:track:{track_id}",
                        "url": f"https://open.spotify.com/track/{track_id}",
                        "score": round(score, 4), "matchedAt": now,
                        "query": f"Spotify public web search: {query}",
                        "notes": "Exact normalized title and artist; Spotify public search result duration agrees within 12 seconds where available.",
                    }
                    accepted += 1
                else:
                    rejected += 1
                    matches[row["id"]] = {
                        "status": "not_found", "matchedAt": now,
                        "query": f"Spotify public web search: {query}",
                        "notes": "Spotify public search did not yield one unique candidate with exact title, artist, and compatible duration.",
                    }
            else:
                rejected += 1
                matches[row["id"]] = {
                    "status": "not_found", "matchedAt": now,
                    "query": f"Spotify public web search: {query}",
                    "notes": "No parseable Spotify track metadata in public search response.",
                }
        except requests.RequestException as exc:
            errors += 1
            print(f"Search request failed for {row['canonical_title']}: {exc}")
        payload["updatedAt"] = datetime.now(timezone.utc).isoformat()
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
        time.sleep(args.pause)

    print(json.dumps({
        "tracks": len(rows), "publicSearchAccepted": accepted,
        "publicSearchRejected": rejected, "requestErrors": errors,
        "matchedTotal": sum(1 for x in matches.values() if x.get("status") == "matched"),
    }, indent=2))
    db.close()


if __name__ == "__main__":
    main()
