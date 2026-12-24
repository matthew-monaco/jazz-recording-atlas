#!/usr/bin/env python3
"""Conservative, cached Spotify track matching for the Jazz Recording Atlas."""
from __future__ import annotations

import argparse
import base64
import difflib
import json
import os
import re
import sqlite3
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

try:
    from scripts.rebuild_album import spotify_search_query_tiers, spotify_candidate_identity
except ModuleNotFoundError as exc:
    if exc.name != "scripts":
        raise
    # Direct script execution puts the scripts directory, not the repository root, on sys.path.
    from rebuild_album import spotify_search_query_tiers, spotify_candidate_identity

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
DEFAULT_CACHE = ROOT / "data" / "spotify-matches.json"


class SpotifyQuotaExceeded(RuntimeError):
    """Spotify development quota is exhausted; stop matching but keep catalog refresh alive."""


class SpotifyRateLimitDeferred(SpotifyQuotaExceeded):
    """A long Spotify Retry-After must be deferred rather than slept through inline."""


def normalize(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def similarity(left: str, right: str) -> float:
    a, b = normalize(left), normalize(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def artist_similarity(target: list[str], candidate: list[dict[str, Any]]) -> float:
    names = [str(item.get("name") or "") for item in candidate]
    if not target or not names:
        return 0.0
    scores = [max(similarity(wanted, actual) for actual in names) for wanted in target]
    return sum(scores) / len(scores)


def spotify_search_all(
    session: requests.Session, query: str, headers: dict[str, str], *,
    max_results: int = 200,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Page search results and flag incomplete windows instead of guessing uniqueness."""
    items, offset, total, truncated = [], 0, None, False
    while offset < max_results:
        response = spotify_get(
            session, f"{API}/search", headers,
            {"q": query, "type": "track", "limit": 50, "offset": offset},
        )
        result = response.json().get("tracks", {}) or {}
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
        if not has_next and total is None:
            break
        if offset >= max_results:
            truncated = True
            break
    if total is not None and len(items) < total:
        truncated = True
    return items, {"total": total, "retrieved": len(items), "truncated": truncated}


def score_track(recording: dict[str, Any], candidate: dict[str, Any]) -> float:
    title_score = similarity(recording["title"], candidate.get("name", ""))
    artist_score = artist_similarity(recording.get("artists", []), candidate.get("artists", []))
    target_duration = recording.get("duration_ms")
    candidate_duration = candidate.get("duration_ms")
    if not target_duration or not candidate_duration:
        duration_score = 0.5
    else:
        delta = abs(int(target_duration) - int(candidate_duration))
        duration_score = max(0.0, 1.0 - delta / 20000.0)
    return 0.65 * title_score + 0.25 * artist_score + 0.10 * duration_score


def retry_after_seconds(value: str | None, fallback: float) -> float:
    if value:
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            from email.utils import parsedate_to_datetime
            try:
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return max(0.0, float(fallback))


def get_token(session: requests.Session, client_id: str, client_secret: str) -> str:
    raw = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    for attempt in range(3):
        response = session.post(
            TOKEN_URL,
            headers={"Authorization": f"Basic {raw}"},
            data={"grant_type": "client_credentials"},
            timeout=30,
        )
        if response.status_code == 429:
            try:
                body = response.json()
            except ValueError:
                body = {}
            reason = (body.get("error") or {}).get("reason")
            delay = retry_after_seconds(response.headers.get("Retry-After"), 2 ** attempt)
            if reason == "QUOTA_EXCEEDED":
                raise SpotifyQuotaExceeded("Spotify development-mode quota exceeded at token endpoint.")
            if delay > 120 or attempt == 2:
                raise SpotifyRateLimitDeferred(f"Spotify token endpoint rate-limited; retry after {delay:g}s.")
            time.sleep(delay)
            continue
        if response.status_code in {500, 502, 503, 504} and attempt < 2:
            time.sleep(min(30, 2 ** attempt))
            continue
        response.raise_for_status()
        return response.json()["access_token"]
    raise SpotifyRateLimitDeferred("Spotify token endpoint exhausted bounded retries.")


def spotify_get(
    session: requests.Session, url: str, headers: dict[str, str], params: dict[str, Any],
    *, max_retries: int = 5,
) -> requests.Response:
    for attempt in range(max_retries + 1):
        response = session.get(url, headers=headers, params=params, timeout=30)
        if response.status_code == 401:
            raise PermissionError("Spotify rejected the access token (HTTP 401).")
        if response.status_code == 429:
            try:
                body = response.json()
            except ValueError:
                body = {}
            reason = (body.get("error") or {}).get("reason")
            if reason == "QUOTA_EXCEEDED":
                raise SpotifyQuotaExceeded("Spotify development-mode quota exceeded; stop and retry after quota resets.")
            delay = retry_after_seconds(response.headers.get("Retry-After"), 2 ** attempt)
            if delay > 120:
                raise SpotifyRateLimitDeferred(f"Spotify HTTP 429; retry after {delay:g}s.")
            if attempt >= max_retries:
                raise SpotifyRateLimitDeferred(f"Spotify HTTP 429 persisted after {max_retries + 1} attempts.")
            time.sleep(delay)
            continue
        if response.status_code in {500, 502, 503, 504} and attempt < max_retries:
            time.sleep(min(2 ** attempt, 30))
            continue
        response.raise_for_status()
        return response
    raise RuntimeError("Spotify request exhausted retries.")


def load_cache(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and raw.get("schemaVersion") == 1:
        return raw.get("matches", {})
    return {}


def save_cache(path: Path, matches: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schemaVersion": 1,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "matches": dict(sorted(matches.items())),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def apply_cache(db: sqlite3.Connection, matches: dict[str, dict[str, Any]]) -> None:
    for recording_id, match in matches.items():
        if not db.execute("SELECT 1 FROM recording WHERE id=?", (recording_id,)).fetchone():
            continue
        db.execute(
            """INSERT INTO spotify_match
               (recording_id,spotify_track_id,spotify_uri,spotify_url,match_status,
                match_score,matched_at,query_used,notes)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(recording_id) DO UPDATE SET
                 spotify_track_id=excluded.spotify_track_id,
                 spotify_uri=excluded.spotify_uri,
                 spotify_url=excluded.spotify_url,
                 match_status=excluded.match_status,
                 match_score=excluded.match_score,
                 matched_at=excluded.matched_at,
                 query_used=excluded.query_used,
                 notes=excluded.notes""",
            (
                recording_id, match.get("trackId"), match.get("uri"), match.get("url"),
                match["status"], match.get("score"), match.get("matchedAt"),
                match.get("query"), match.get("notes"),
            ),
        )


def invalidate_stale_isrc_matches(
    db: sqlite3.Connection, matches: dict[str, dict[str, Any]],
) -> int:
    """Drop cached automatic matches that no longer agree with current MusicBrainz ISRCs.

    Older matcher versions could automatically accept a title/artist match even when
    MusicBrainz already had an ISRC. Once an ISRC is imported, that cached decision
    must not mask a fresh exact-ISRC lookup.
    """
    invalidated = 0
    for recording_id, match in list(matches.items()):
        if match.get("status") != "matched":
            continue
        current_isrcs = {
            re.sub(r"[^A-Z0-9]", "", str(row[0]).upper())
            for row in db.execute(
                """SELECT DISTINCT external_id
                   FROM recording_identifier_observation
                   WHERE recording_id=? AND namespace='isrc'""",
                (recording_id,),
            )
        }
        if not current_isrcs:
            continue
        query = str(match.get("query") or "")
        cached_isrc = re.fullmatch(r"isrc:([A-Z0-9]+)", query, re.IGNORECASE)
        if cached_isrc and cached_isrc.group(1).upper() in current_isrcs:
            continue
        matches.pop(recording_id, None)
        db.execute("DELETE FROM spotify_match WHERE recording_id=?", (recording_id,))
        invalidated += 1
    return invalidated


def recording_rows(db: sqlite3.Connection, limit: int | None) -> list[sqlite3.Row]:
    db.row_factory = sqlite3.Row
    sql = """SELECT r.id,r.canonical_title,r.duration_ms,
                    GROUP_CONCAT(DISTINCT rac.credited_name) AS artist_names,
                    COALESCE((SELECT GROUP_CONCAT(DISTINCT rio.external_id)
                              FROM recording_identifier_observation rio
                              WHERE rio.recording_id=r.id AND rio.namespace='isrc'), '') AS isrcs
             FROM recording r
             LEFT JOIN recording_artist_credit rac ON rac.recording_id=r.id
             WHERE r.review_status IN ('verified','needs_review','candidate')
             AND (
               SELECT COUNT(DISTINCT rio.external_id)
               FROM recording_identifier_observation rio
               WHERE rio.recording_id=r.id AND rio.namespace='spotify-track'
             ) = 0
             AND NOT EXISTS (
               SELECT 1 FROM spotify_match sm
               WHERE sm.recording_id=r.id
                 AND (
                   sm.match_status='matched'
                   OR (
                     sm.match_status IN ('not_found','needs_review')
                     AND (
                       NOT EXISTS (
                         SELECT 1 FROM recording_identifier_observation rio
                         WHERE rio.recording_id=r.id AND rio.namespace='isrc'
                       )
                       OR sm.query_used LIKE 'isrc:%'
                     )
                   )
                 )
             )
             GROUP BY r.id
             ORDER BY r.canonical_title COLLATE NOCASE,r.id"""
    if limit is not None:
        sql += " LIMIT ?"
        return db.execute(sql, (limit,)).fetchall()
    return db.execute(sql).fetchall()


def query_for(title: str, artists: list[str]) -> str:
    # Spotify's field filters are preferable to broad free-text searches.
    artist = artists[0] if artists else ""
    return f'track:"{title}"' + (f' artist:"{artist}"' if artist else "")


def query_for_isrc(isrc: str) -> str:
    """Use the recording ISRC already imported from MusicBrainz as the strongest lookup key."""
    value = re.sub(r"[^A-Z0-9]", "", isrc.upper())
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", value):
        raise ValueError(f"Invalid ISRC: {isrc!r}")
    return f"isrc:{value}"


def match_one(
    session: requests.Session, headers: dict[str, str], row: sqlite3.Row,
    *, pause: float,
) -> dict[str, Any]:
    artists = [name.strip() for name in (row["artist_names"] or "").split(",") if name.strip()]
    isrcs = [value.strip().upper() for value in (row["isrcs"] or "").split(",") if value.strip()]
    track = {
        "title": row["canonical_title"], "artist": artists[0] if artists else "",
        "artist_credits": [{"name": name} for name in artists],
        "duration_ms": row["duration_ms"], "isrcs": isrcs,
    }
    tiers = spotify_search_query_tiers(track)
    now = datetime.now(timezone.utc).isoformat()
    attempted = []
    best_review = None
    for tier, request_query in tiers:
        items, page_info = spotify_search_all(session, request_query, headers)
        attempted.append({"tier": tier, "query": request_query, **page_info})
        time.sleep(pause)
        if page_info["truncated"]:
            return {
                "status": "needs_review", "matchedAt": now, "query": request_query,
                "notes": "Spotify search result window was truncated; no unique recording ID assigned.",
            }
        if not items:
            continue

        accepted = []
        for candidate in items:
            is_match, score, evidence = spotify_candidate_identity(track, candidate)
            if is_match:
                accepted.append((score, candidate, evidence))
        accepted.sort(key=lambda x: x[0], reverse=True)
        if not accepted:
            # Keep a fuzzy suggestion for human review, but never promote it.
            fuzzy = sorted(((score_track(
                {"title": row["canonical_title"], "duration_ms": row["duration_ms"], "artists": artists},
                item), item) for item in items), key=lambda x: x[0], reverse=True)
            if fuzzy and (best_review is None or fuzzy[0][0] > best_review[0]):
                best_review = (fuzzy[0][0], fuzzy[0][1], request_query)
            continue

        if len(accepted) > 1:
            score, candidate, evidence = accepted[0]
            return {
                "status": "needs_review", "trackId": candidate.get("id"),
                "uri": candidate.get("uri"),
                "url": (candidate.get("external_urls") or {}).get("spotify"),
                "score": round(score / 175.0, 4), "matchedAt": now,
                "query": request_query,
                "notes": f"Multiple Spotify recordings satisfy normalized title, artist and duration; ambiguous. Evidence: {evidence}",
            }

        score, candidate, evidence = accepted[0]
        candidate_isrc = str((candidate.get("external_ids") or {}).get("isrc") or "").upper()
        isrc_match = bool(isrcs and candidate_isrc and candidate_isrc in isrcs)
        if isrcs and not isrc_match:
            return {
                "status": "needs_review", "trackId": candidate.get("id"),
                "uri": candidate.get("uri"),
                "url": (candidate.get("external_urls") or {}).get("spotify"),
                "score": round(score / 175.0, 4), "matchedAt": now,
                "query": request_query,
                "notes": "Title, artist, variant and duration align, but Spotify did not expose a matching ISRC; exact recording identity remains unverified.",
            }
        return {
            "status": "matched", "trackId": candidate.get("id"),
            "uri": candidate.get("uri"),
            "url": (candidate.get("external_urls") or {}).get("spotify"),
            "score": round(score / 175.0, 4), "matchedAt": now,
            "query": request_query,
            "notes": "Exact MusicBrainz ISRC plus normalized title/artist/variant/duration."
                    if isrc_match else
                    "Unique normalized title/artist/variant and near-identical duration match.",
        }

    if best_review:
        score, candidate, query = best_review
        return {
            "status": "needs_review", "trackId": candidate.get("id"),
            "uri": candidate.get("uri"),
            "url": (candidate.get("external_urls") or {}).get("spotify"),
            "score": round(score, 4), "matchedAt": now, "query": query,
            "notes": "Fuzzy suggestion only; it failed strict recording identity checks. No automatic Spotify ID assigned.",
        }
    return {
        "status": "not_found", "matchedAt": now,
        "query": json.dumps(attempted, ensure_ascii=False),
        "notes": "No Spotify candidate passed normalized title, artist, variant and duration checks.",
    }

def run_matching(
    db: sqlite3.Connection, session: requests.Session, token: str,
    cache_path: Path, *, limit: int | None = None, pause: float = 0.25,
) -> tuple[int, int, bool]:
    matches = load_cache(cache_path)
    invalidated = invalidate_stale_isrc_matches(db, matches)
    if invalidated:
        print(f"Spotify: invalidated {invalidated} cached match(es) after MusicBrainz ISRC updates")
    apply_cache(db, matches)
    headers = {"Authorization": f"Bearer {token}"}
    rows = recording_rows(db, limit)
    matched = reviewed = 0
    paused = False
    for index, row in enumerate(rows, 1):
        try:
            result = match_one(session, headers, row, pause=pause)
        except SpotifyQuotaExceeded as exc:
            # Spotify quota exhaustion must not block catalog export/deployment.
            # Completed matches are saved below before this function returns.
            print(f"Spotify matching paused before completing the queue: {exc}")
            paused = True
            break
        except PermissionError:
            # Refresh once on token expiry; a second failure is surfaced.
            refreshed = get_token(
                session, os.environ.get("SPOTIFY_CLIENT_ID", ""),
                os.environ.get("SPOTIFY_CLIENT_SECRET", ""),
            )
            headers["Authorization"] = f"Bearer {refreshed}"
            result = match_one(session, headers, row, pause=pause)
        matches[row["id"]] = result
        if result["status"] == "matched":
            matched += 1
        elif result["status"] == "needs_review":
            reviewed += 1
        apply_cache(db, {row["id"]: result})
        db.commit()
        if index % 100 == 0:
            save_cache(cache_path, matches)
            print(f"Spotify: processed {index}/{len(rows)}; matched {matched}; review {reviewed}")
    save_cache(cache_path, matches)
    return matched, reviewed, paused


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--cache", default=str(DEFAULT_CACHE))
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--pause", type=float, default=0.25)
    args = parser.parse_args()
    client_id = os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise SystemExit("Missing SPOTIFY_CLIENT_ID or SPOTIFY_CLIENT_SECRET.")
    session = requests.Session()
    try:
        bearer = get_token(session, client_id, client_secret)
    except SpotifyQuotaExceeded as exc:
        print(f"Spotify token acquisition deferred by quota/rate limit: {exc}")
        return
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        matched, reviewed, paused = run_matching(
            db, session, bearer, Path(args.cache), limit=args.limit, pause=args.pause,
        )
    if paused:
        print(f"Spotify matching paused early: {matched} automatic matches, {reviewed} candidates needing review; unprocessed recordings remain pending.")
    else:
        print(f"Spotify matching completed: {matched} automatic matches, {reviewed} candidates needing review.")


if __name__ == "__main__":
    main()
