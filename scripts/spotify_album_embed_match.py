#!/usr/bin/env python3
"""Extract exact track IDs from Spotify's public album embed pages.

The album pages are selected by the pilot manifest's original release/track order.
Each extracted ID is accepted only when the Spotify embed metadata supplies a
matching track title, artist, and compatible duration. The album index is used
only to disambiguate same-title versions within the album.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import requests

ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")


def norm(value: str) -> str:
    import unicodedata
    value = unicodedata.normalize("NFKD", value.casefold().replace("&", " and "))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def normalized_track_title(value: str) -> str:
    value = re.sub(r"\s*\((?:feat\.?|featuring)\s+[^)]*\)\s*$", "", value, flags=re.IGNORECASE)
    value = re.sub(
        r"\s+-\s+(?:(?:(?:19|20)\d{2}\s+)?(?:digital\s+)?remaster(?:ed)?(?:\s+(?:19|20)\d{2})?(?:\s*/\s*rudy van gelder edition)?"
        r"|rudy van gelder edition(?:\s*/\s*(?:(?:19|20)\d{2}\s+)?(?:digital\s+)?remaster(?:ed)?(?:\s+(?:19|20)\d{2})?)?"
        r"|rudy van gelder remaster(?:ed)?(?:\s+(?:19|20)\d{2})?)\s*$",
        "", value, flags=re.IGNORECASE,
    )
    value = re.sub(r"\s*\((?:take\s+\d+)\)\s*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+-\s+instrumental\s*$", "", value, flags=re.IGNORECASE)
    normalized = norm(value)
    # Spotify uses a few display-title variants for the same album recording.
    aliases = {
        "blue seven": "blue 7",
        "better get hit in your soul": "better git it in your soul",
        "self portrait in three colours": "self portrait in three colors",
    }
    return aliases.get(normalized, normalized)


def title_match_set(title: str, aliases: list[str] | None = None) -> set[str]:
    """Normalized canonical title plus explicitly sourced edition-display aliases."""
    return {normalized_track_title(value) for value in [title, *(aliases or [])]}


def manifest_title_aliases(album_spec: dict[str, Any], canonical_title: str) -> list[str]:
    """Find explicit aliases without depending on punctuation/case in MB titles."""
    alias_map = album_spec.get("spotify_title_aliases", {})
    aliases = []
    for key, values in alias_map.items():
        if norm(str(key)) != norm(canonical_title):
            continue
        if isinstance(values, str):
            aliases.append(values)
        elif isinstance(values, (list, tuple)):
            aliases.extend(str(value) for value in values if isinstance(value, str) and value.strip())
    return aliases


def manifest_artist_names(recording_artist_names: str | None, album_spec: dict[str, Any]) -> list[str]:
    """Add only explicitly supplied artist-name aliases for this album."""
    names = [norm(x.strip()) for x in (recording_artist_names or "").split(",") if x.strip()]
    names.extend(norm(str(x)) for x in album_spec.get("spotify_artist_aliases", []) if str(x).strip())
    return list(dict.fromkeys(names))


class ScriptParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_script = False
        self.current = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.in_script = True
            self.current = []

    def handle_endtag(self, tag):
        if tag == "script" and self.in_script:
            self.scripts.append("".join(self.current))
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.current.append(data)


def track_objects(value: Any):
    if isinstance(value, dict):
        uri = value.get("uri")
        track_id = value.get("id")
        if isinstance(uri, str) and uri.startswith("spotify:track:"):
            track_id = uri.rsplit(":", 1)[-1]
        name = value.get("name") or value.get("title")
        is_track = value.get("type") == "track" or (
            isinstance(uri, str) and uri.startswith("spotify:track:")
        )
        if is_track and isinstance(track_id, str) and ID_RE.fullmatch(track_id) and isinstance(name, str):
            artists = value.get("artists") or value.get("artist") or value.get("subtitle") or []
            if isinstance(artists, str):
                artists = [{"name": artists}]
            elif isinstance(artists, dict):
                artists = [artists]
            yield {
                "id": track_id,
                "name": name,
                "artists": artists,
                "duration_ms": value.get("duration_ms") or value.get("durationMs") or value.get("duration"),
            }
        for child in value.values():
            yield from track_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from track_objects(child)


def duration_match_allowed(
    expected_ms: int | None,
    candidate_ms: int | None,
    album_spec: dict[str, Any],
    title: str,
    expected_position: int,
    candidate_position: int,
) -> tuple[bool, str | None]:
    if expected_ms is None or candidate_ms is None:
        return False, None
    difference = abs(int(expected_ms) - int(candidate_ms))
    if difference <= 7000:
        return True, None
    policy = (album_spec.get("spotify_duration_tolerance_by_track") or {}).get(title) or {}
    tolerance = int(policy.get("tolerance_ms") or 7000)
    reason = str(policy.get("reason") or "").strip()
    # Wider tolerances are exceptional, bounded, and only valid for the exact
    # track position in the pinned album embed. No global fuzzy relaxation.
    if 7000 < tolerance <= 60000 and difference <= tolerance and candidate_position == expected_position and reason:
        return True, (
            f"Explicit manifest duration exception ({difference} ms difference; "
            f"{tolerance} ms maximum) at the exact original album track position: {reason}"
        )
    return False, None


def parse_album(html: str) -> list[dict[str, Any]]:
    parser = ScriptParser()
    parser.feed(html)
    found = {}
    for source in parser.scripts:
        try:
            parsed = json.loads(source)
        except (ValueError, TypeError):
            continue
        for item in track_objects(parsed):
            found[item["id"]] = item
    # Also inspect raw HTML for URI+metadata objects serialized outside script tags.
    if not found:
        for m in re.finditer(r"spotify:track:([A-Za-z0-9]{22})", html):
            track_id = m.group(1)
            window = html[max(0, m.start()-4000):min(len(html),m.end()+4000)]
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


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/pilot-spotify.sqlite3")
    ap.add_argument("--cache", default="data/spotify-matches.json")
    ap.add_argument("--manifest", default="data/next-pilot-albums.json")
    ap.add_argument("--artifact-dir", default="artifacts")
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    records = db.execute("""
        SELECT r.id,r.canonical_title,r.duration_ms,
               GROUP_CONCAT(DISTINCT rac.credited_name) AS artist_names
        FROM recording r LEFT JOIN recording_artist_credit rac ON rac.recording_id=r.id
        GROUP BY r.id
    """).fetchall()
    by_title = {}
    for row in records:
        by_title.setdefault(norm(row["canonical_title"]), []).append(row)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    album_specs = manifest["albums"]

    cache_path = Path(args.cache)
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {"schemaVersion":1,"matches":{}}
    matches = cache.setdefault("matches", {})
    session = requests.Session()
    session.headers.update({
        "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language":"en-US,en;q=0.9",
    })
    Path(args.artifact_dir).mkdir(parents=True, exist_ok=True)
    report = {"albums": [], "accepted": 0, "unmatched": []}

    for album_spec in album_specs:
        album = album_spec["album"]
        album_id = album_spec["spotify_album_id"]
        url = f"https://open.spotify.com/embed/album/{album_id}?utm_source=generator&theme=0"
        response = session.get(url, timeout=30)
        response.raise_for_status()
        html = response.text
        Path(args.artifact_dir, f"spotify-embed-{re.sub(r'[^a-z0-9]+','-',album.casefold()).strip('-')}.html").write_text(html, encoding="utf-8")
        candidates = parse_album(html)
        album_report = {"album":album,"spotifyAlbumId":album_id,"htmlBytes":len(html),"trackObjects":len(candidates),"tracks":[]}
        # The approved manifest defines the original-program order. This avoids
        # depending on optional release_appearance tables in isolated pilot DBs.
        album_rows = []
        for position, title in enumerate(album_spec["tracks"], start=1):
            candidates_for_title = by_title.get(norm(title), [])
            if len(candidates_for_title) != 1:
                raise RuntimeError(
                    f"Expected one catalog recording for {album} track {position} ({title}); "
                    f"found {len(candidates_for_title)}."
                )
            album_rows.append((position, candidates_for_title[0]))
        for position, row in album_rows:
            if matches.get(row["id"], {}).get("status") == "matched":
                album_report["tracks"].append({"title":row["canonical_title"],"trackId":matches[row["id"]].get("trackId"),"position":position,"source":"pre-existing exact MusicBrainz Spotify relationship"})
                continue
            target_title = normalized_track_title(row["canonical_title"])
            title_aliases = manifest_title_aliases(album_spec, row["canonical_title"])
            accepted_titles = title_match_set(row["canonical_title"], title_aliases)
            title_matches = [x for x in candidates if normalized_track_title(x["name"]) in accepted_titles]
            artist_names = manifest_artist_names(row["artist_names"], album_spec)
            compatible = []
            duration_override_notes = {}
            for item in title_matches:
                candidate_position = next(
                    (index for index, candidate in enumerate(candidates, start=1)
                     if candidate.get("id") == item.get("id")),
                    0,
                )
                candidate_artists = item.get("artists") or []
                if isinstance(candidate_artists, str):
                    candidate_artists = [{"name":candidate_artists}]
                candidate_names = [norm(str(a.get("name") or "")) for a in candidate_artists if isinstance(a,dict)]
                artist_ok = not artist_names or any(
                    wanted == actual or wanted in actual or actual in wanted
                    or (
                        len(re.sub(r"\s+(?:quintet|quartet|trio|orchestra)$", "", wanted).split()) >= 2
                        and re.sub(r"\s+(?:quintet|quartet|trio|orchestra)$", "", wanted) in actual
                    )
                    for wanted in artist_names for actual in candidate_names
                )
                duration = row["duration_ms"]
                candidate_duration = item.get("duration_ms")
                duration_ok, duration_note = duration_match_allowed(
                    duration, candidate_duration, album_spec, row["canonical_title"],
                    position, candidate_position,
                )
                if artist_ok and duration_ok:
                    compatible.append(item)
                    if duration_note:
                        duration_override_notes[item["id"]] = duration_note
            # When a release contains alternate takes with the same title,
            # use the original album's track number to select the corresponding
            # position in the Spotify album program (e.g. Waltz for Debby).
            if len(compatible) > 1:
                at_original_position = [
                    item for embed_position, item in enumerate(candidates, start=1)
                    if embed_position == position and item in compatible
                ]
                if len(at_original_position) == 1:
                    compatible = at_original_position
            if len(compatible) == 1:
                item = compatible[0]
                track_id = item["id"]
                matches[row["id"]] = {
                    "status":"matched","trackId":track_id,"uri":f"spotify:track:{track_id}",
                    "url":f"https://open.spotify.com/track/{track_id}","score":1.0,
                    "matchedAt":datetime.now(timezone.utc).isoformat(),
                    "query":f"Spotify album embed {album_id}, track {position}",
                    "notes":duration_override_notes.get(track_id) or "Unique exact-title track in the corresponding Spotify album embed; artist credit and duration independently agree."
                }
                report["accepted"] += 1
                album_report["tracks"].append({"title":row["canonical_title"],"trackId":track_id,"position":position})
            else:
                report["unmatched"].append(row["canonical_title"])
                album_report["tracks"].append({"title":row["canonical_title"],"position":position,"candidateCount":len(compatible)})
        report["albums"].append(album_report)
        time.sleep(1.1)

    cache["updatedAt"] = datetime.now(timezone.utc).isoformat()
    cache_path.write_text(json.dumps(cache,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    Path(args.artifact_dir,"spotify-embed-match-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    db.close()


if __name__ == "__main__":
    main()
