#!/usr/bin/env python3
"""Optional cross-catalogue Spotify ID discovery adapters.

Providers only nominate Spotify IDs. Every nomination is checked against the
MusicBrainz recording identity (ISRC when available), title, artist and duration
before it can be written to a research report.
"""
from __future__ import annotations

import os
import re
import time
from typing import Any
from urllib.parse import urlparse

import requests

SPOTIFY_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")
SPOTIFY_URL_RE = re.compile(r"(?:open\.spotify\.com/track/|spotify:track:)([A-Za-z0-9]{22})")


def norm(value: Any) -> str:
    import unicodedata
    value = unicodedata.normalize("NFKD", str(value or "").casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def spotify_id_from(value: Any) -> str | None:
    if isinstance(value, str):
        if SPOTIFY_ID_RE.fullmatch(value):
            return value
        match = SPOTIFY_URL_RE.search(value)
        return match.group(1) if match else None
    return None


def find_spotify_id(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("spotify_id", "spotify_track_id", "spotify", "url", "link", "uri", "href", "id"):
            candidate = spotify_id_from(value.get(key))
            if candidate:
                if key != "id" or value.get("source") == "spotify" or value.get("platform") == "spotify":
                    return candidate
        for child in value.values():
            candidate = find_spotify_id(child)
            if candidate:
                return candidate
    elif isinstance(value, list):
        for child in value:
            candidate = find_spotify_id(child)
            if candidate:
                return candidate
    return None


def provider_identity_ok(track: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, str]:
    title = norm(track.get("title"))
    candidate_title = norm(candidate.get("title") or candidate.get("name"))
    if not title or not candidate_title or title != candidate_title:
        return False, "title mismatch or missing"
    wanted_artists = [norm(track.get("artist"))]
    wanted_artists.extend(norm(x.get("name")) for x in track.get("artist_credits", [])
                          if isinstance(x, dict))
    wanted_artists = [x for x in wanted_artists if x]
    got_artists = candidate.get("artists") or candidate.get("artist") or []
    if isinstance(got_artists, str):
        got_artists = [got_artists]
    got_names = [norm(x.get("name") if isinstance(x, dict) else x) for x in got_artists]
    got_names = [x for x in got_names if x]
    if not wanted_artists or not got_names or not any(
        wanted == actual or wanted in actual or actual in wanted
        for wanted in wanted_artists for actual in got_names
    ):
        return False, "artist mismatch or missing"
    wanted_isrcs = {str(x).upper().replace("-", "") for x in track.get("isrcs", []) if x}
    candidate_isrc = str(candidate.get("isrc") or "").upper().replace("-", "")
    if wanted_isrcs and candidate_isrc not in wanted_isrcs:
        return False, "ISRC missing or conflicting"
    wanted_duration = track.get("duration_ms")
    got_duration = candidate.get("duration_ms")
    if got_duration is None and candidate.get("duration") is not None:
        got_duration = int(float(candidate["duration"]) * 1000)
    if wanted_duration is not None:
        if got_duration is None or abs(int(wanted_duration) - int(got_duration)) > 12000:
            return False, "duration missing or outside 12-second tolerance"
    return True, "title, artist, ISRC (when available), and duration agree"


def _get_json(session: requests.Session, url: str, headers: dict[str, str],
              params: dict[str, str] | None = None) -> dict[str, Any]:
    response = None
    for attempt in range(2):
        try:
            response = session.get(url, headers=headers, params=params, timeout=12)
        except requests.RequestException:
            if attempt == 0:
                time.sleep(1)
                continue
            raise
        if response.status_code == 403 or response.status_code in (500, 502, 503, 504):
            if attempt == 0:
                time.sleep(1)
                continue
        if response.status_code == 429:
            try:
                delay = max(0.0, float(response.headers.get("Retry-After", "0")))
            except (TypeError, ValueError):
                delay = 0.0
            if attempt == 0 and delay <= 3:
                time.sleep(delay)
                continue
        response.raise_for_status()
        break
    if response is None:
        raise requests.RequestException("provider request returned no response")
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("provider returned a non-object response")
    return payload


def sonovault_candidate(session: requests.Session, track: dict[str, Any],
                        api_key: str) -> tuple[str | None, dict[str, Any]]:
    headers = {"x-api-key": api_key}
    base = "https://api.sonovault.now/v1/tracks"
    diagnostics: dict[str, Any] = {"provider": "sonovault", "status": "not_found"}
    for isrc in track.get("isrcs", []) or []:
        try:
            detail = _get_json(session, f"{base}/isrc/{isrc}", headers)
            ok, reason = provider_identity_ok(track, detail)
            links = _get_json(session, f"{base}/links", headers, {"isrc": isrc})
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                diagnostics.setdefault("isrc_not_found", []).append(isrc)
                continue
            raise
        spotify_id = find_spotify_id(links)
        diagnostics["lookup"] = {"isrc": isrc, "identity_ok": ok, "identity_reason": reason}
        if spotify_id and ok:
            diagnostics.update(status="matched", spotify_track_id=spotify_id)
            return spotify_id, diagnostics
    # Search by artist/title when MusicBrainz has no ISRC for this recording.
    # Sonovault returns recording metadata; only strict title/artist/duration
    # matches are followed through to its Spotify cross-platform link resolver.
    if not (track.get("isrcs") or []):
        search = _get_json(session, f"{base}/search", headers, {
            "artist": str(track.get("artist") or ""),
            "title": str(track.get("title") or ""),
            "limit": "10",
        })
        for candidate in search.get("results", []) if isinstance(search.get("results"), list) else []:
            ok, reason = provider_identity_ok(track, candidate)
            if not ok:
                continue
            sonovault_id = candidate.get("id")
            if sonovault_id is None:
                continue
            links = _get_json(session, f"{base}/links", headers, {"id": str(sonovault_id)})
            spotify_id = find_spotify_id(links)
            if spotify_id:
                diagnostics.update(status="matched", spotify_track_id=spotify_id,
                                   lookup={"method": "artist_title_search", "identity_reason": reason})
                return spotify_id, diagnostics

    mbid = str(track.get("recording_mbid") or "").strip()
    if mbid and not track.get("isrcs"):
        links = _get_json(session, f"{base}/links", headers, {"musicbrainz_id": mbid})
        diagnostics["musicbrainz_lookup"] = "candidate links returned; no independent recording metadata to verify"
        # A MusicBrainz ID-only crosswalk is retained as a lead, not auto-accepted.
        candidate = find_spotify_id(links)
        if candidate:
            diagnostics.update(status="needs_review", candidate_spotify_track_id=candidate)
    return None, diagnostics


def musicfetch_candidate(session: requests.Session, track: dict[str, Any],
                         api_key: str, country: str = "US") -> tuple[str | None, dict[str, Any]]:
    diagnostics: dict[str, Any] = {"provider": "musicfetch", "status": "not_found"}
    for isrc in track.get("isrcs", []) or []:
        try:
            payload = _get_json(
                session, "https://api.musicfetch.io/isrc",
                {"x-token": api_key},
                {"isrc": isrc, "services": "spotify", "country": country},
            )
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                diagnostics.setdefault("isrc_not_found", []).append(isrc)
                continue
            raise
        candidate = payload.get("result") if isinstance(payload.get("result"), dict) else payload
        # Musicfetch's documented response example reports duration in ms
        # (e.g. 241466), unlike Sonovault's duration-in-seconds field.
        candidate = dict(candidate)
        if candidate.get("duration") is not None and int(candidate["duration"]) > 10000:
            candidate["duration_ms"] = int(candidate["duration"])
        ok, reason = provider_identity_ok(track, candidate)
        spotify_id = find_spotify_id(candidate.get("services") or candidate)
        diagnostics["lookup"] = {"isrc": isrc, "identity_ok": ok, "identity_reason": reason}
        if spotify_id and ok:
            diagnostics.update(status="matched", spotify_track_id=spotify_id)
            return spotify_id, diagnostics
    return None, diagnostics


def external_spotify_candidates(track: dict[str, Any],
                                 session: requests.Session | None = None) -> list[dict[str, Any]]:
    """Run configured cross-catalogue providers; no secret means a recorded skip."""
    session = session or requests.Session()
    results = []
    providers = [
        ("SONOVAULT_API_KEY", sonovault_candidate),
        ("MUSICFETCH_API_KEY", musicfetch_candidate),
    ]
    for env_name, resolver in providers:
        key = os.getenv(env_name)
        if not key:
            results.append({"provider": env_name.removesuffix("_API_KEY").lower(),
                            "status": "not_configured"})
            continue
        try:
            track_id, diagnostics = resolver(session, track, key)
            if track_id:
                diagnostics["spotify_track_id"] = track_id
            results.append(diagnostics)
        except Exception as exc:
            results.append({"provider": env_name.removesuffix("_API_KEY").lower(),
                            "status": "unavailable",
                            "error": f"{type(exc).__name__}: {exc}"})
    return results


if __name__ == "__main__":
    raise SystemExit("Import external_spotify_candidates from the album research workflow.")
