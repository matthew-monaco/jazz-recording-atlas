#!/usr/bin/env python3
"""Fetch only the MusicBrainz releases already curated in album-pipeline manifests.

This is the low-disk alternative to downloading the global MusicBrainz dumps.
It stores complete release JSON responses (including recordings and relationship
credits) and an auditable manifest. Requests are serialized to respect the
MusicBrainz Web Service rate limit. Existing verified responses are reused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPO_URL = "https://github.com/matthew-monaco/jazz-recording-atlas"
API = "https://musicbrainz.org/ws/2/release/"
INCLUDES = " ".join((
    "recordings", "artists", "artist-credits", "labels", "release-groups",
    "artist-rels", "recording-level-rels", "work-rels", "work-level-rels",
))
MBID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_seeds(manifest_dir: Path) -> list[dict]:
    seeds = {}
    for path in sorted(manifest_dir.glob("batch-*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Cannot read seed manifest {path}: {exc}") from exc
        for album in document.get("albums", []):
            mbid = str(album.get("musicbrainz_release_id") or "").lower()
            if not MBID_RE.fullmatch(mbid):
                continue
            entry = seeds.setdefault(mbid, {
                "release_mbid": mbid,
                "album_title": album.get("album"),
                "artist": album.get("artist"),
                "seed_release_year": album.get("release_year"),
                "source_batches": [],
                "seed_track_titles": album.get("tracks") or [],
                "original_release_assertion": album.get("musicbrainz_release_is_original"),
                "original_release_note": album.get("musicbrainz_release_note"),
                "source_page": album.get("source_page"),
            })
            entry["source_batches"].append(path.name)
    discovery_path = manifest_dir.parent / "musicbrainz-catalog" / "discovery-queue.json"
    if discovery_path.exists():
        try:
            discovery = json.loads(discovery_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Cannot read discovery queue {discovery_path}: {exc}") from exc
        for candidate in discovery.get("candidates", []):
            mbid = str(candidate.get("release_mbid") or "").lower()
            if not MBID_RE.fullmatch(mbid):
                continue
            seeds.setdefault(mbid, {
                "release_mbid": mbid,
                "album_title": candidate.get("title"),
                "artist": candidate.get("artist"),
                "seed_release_year": candidate.get("first_release_date"),
                "source_batches": ["automated-musicbrainz-discovery"],
                "seed_track_titles": [],
                "original_release_assertion": None,
                "original_release_note": "Automated MusicBrainz jazz-tag discovery candidate; original pressing not verified.",
                "source_page": f"https://musicbrainz.org/release/{mbid}",
                "discovery": {
                    "release_group_mbid": candidate.get("release_group_mbid"),
                    "discovery_query": candidate.get("discovery_query"),
                    "discovered_at": candidate.get("discovered_at"),
                    "candidate_status": "unreviewed",
                },
            })
    return [seeds[key] for key in sorted(seeds)]


def read_cached(path: Path, mbid: str) -> tuple[dict, str] | None:
    try:
        raw = path.read_bytes()
        document = json.loads(raw)
        if document.get("id") != mbid or not isinstance(document.get("media"), list):
            return None
        return document, sha256_bytes(raw)
    except (OSError, json.JSONDecodeError):
        return None


def fetch_release(mbid: str, timeout: int = 60) -> bytes:
    query = urlencode({"fmt": "json", "inc": INCLUDES})
    request = Request(
        f"{API}{mbid}?{query}",
        headers={
            "User-Agent": "JazzRecordingAtlas/1.0 (https://github.com/matthew-monaco/jazz-recording-atlas)",
            "Accept": "application/json",
        },
    )
    for attempt in range(6):
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.read()
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 5:
                detail = exc.read().decode("utf-8", errors="replace")[:2000]
                raise RuntimeError(f"MusicBrainz HTTP {exc.code} for {mbid}: {detail}") from exc
            retry_after = exc.headers.get("Retry-After")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else min(60, 2 ** attempt)
            time.sleep(delay)
        except (URLError, TimeoutError):
            if attempt == 5:
                raise
            time.sleep(min(60, 2 ** attempt))
    raise RuntimeError(f"MusicBrainz request failed after retries: {mbid}")


def run(manifest_dir: Path, output_dir: Path, limit: int = 0, request_interval: float = 1.1) -> dict:
    seeds = load_seeds(manifest_dir)
    if limit:
        seeds = seeds[:limit]
    releases_dir = output_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    index = []
    fetched = reused = 0
    failures = []
    last_request = 0.0

    for number, seed in enumerate(seeds, 1):
        mbid = seed["release_mbid"]
        target = releases_dir / f"{mbid}.json"
        cached = read_cached(target, mbid)
        if cached:
            payload, digest = cached
            state = "reused"
            reused += 1
        else:
            wait = request_interval - (time.monotonic() - last_request)
            if last_request and wait > 0:
                time.sleep(wait)
            try:
                raw = fetch_release(mbid)
                last_request = time.monotonic()
                payload = json.loads(raw)
                if payload.get("id") != mbid:
                    raise RuntimeError(f"MusicBrainz response ID mismatch for {mbid}")
                if not isinstance(payload.get("media"), list):
                    raise RuntimeError(f"MusicBrainz response has no media/tracklist for {mbid}")
            except Exception as exc:
                failure = {
                    "release_mbid": mbid,
                    "album_title": seed.get("album_title"),
                    "error": f"{type(exc).__name__}: {exc}",
                    "failed_at": datetime.now(timezone.utc).isoformat(),
                    "retry_policy": "retry on a later collection cycle; continue with remaining releases",
                }
                failures.append(failure)
                index.append({**seed, "fetch_state": "failed_skipped", "failure": failure})
                print(f"[{number}/{len(seeds)}] FAILED/SKIPPED: {seed.get('album_title')} ({mbid}): {failure['error']}", flush=True)
                continue
            digest = sha256_bytes(raw)
            temporary = target.with_suffix(".json.partial")
            temporary.write_bytes(raw)
            temporary.replace(target)
            state = "fetched"
            fetched += 1

        media = payload.get("media") or []
        observed_tracks = sum(len(m.get("tracks") or []) for m in media)
        index.append({
            **seed,
            "fetch_state": state,
            "response_sha256": digest,
            "response_path": str(target.relative_to(output_dir)),
            "musicbrainz_title": payload.get("title"),
            "musicbrainz_date": payload.get("date"),
            "musicbrainz_status": payload.get("status"),
            "musicbrainz_country": payload.get("country"),
            "release_group_mbid": (payload.get("release-group") or {}).get("id"),
            "media_count": len(media),
            "observed_track_count": observed_tracks,
            "expected_track_count": sum(
                int(m["track-count"]) for m in media
                if str(m.get("track-count", "")).isdigit()
            ) if media and all(str(m.get("track-count", "")).isdigit() for m in media) else None,
        })
        print(f"[{number}/{len(seeds)}] {state}: {seed.get('album_title')} ({mbid})", flush=True)

    manifest = {
        "dataset": "musicbrainz-curated-release-api-snapshot",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": "MusicBrainz Web Service v2",
        "request_includes": INCLUDES.split(),
        "seed_manifest_directory": str(manifest_dir),
        "seed_release_count": len(seeds),
        "fetched_count": fetched,
        "reused_count": reused,
        "failed_skipped_count": len(failures),
        "failures": failures,
        "release_count": len(index),
        "releases": index,
        "scope_note": "This is a curated release subset, not a complete MusicBrainz database dump.",
        "publication_note": "Seed original-release assertions are preserved as source claims; API responses do not independently prove first-pressing status.",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    temporary_manifest = manifest_path.with_suffix(".json.partial")
    temporary_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_manifest.replace(manifest_path)
    return {
        "manifest": str(manifest_path),
        "release_count": len(index),
        "fetched_count": fetched,
        "reused_count": reused,
        "failed_skipped_count": len(failures),
        "total_tracks_observed": sum(item.get("observed_track_count", 0) for item in index),
        "output_bytes": sum(p.stat().st_size for p in releases_dir.glob("*.json")),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-dir", type=Path, default=Path("data/album-pipeline"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/musicbrainz-catalog"))
    parser.add_argument("--limit", type=int, default=0, help="Optional maximum number of releases (0 = all curated seeds)")
    parser.add_argument("--request-interval", type=float, default=1.1)
    args = parser.parse_args()
    if args.limit < 0 or args.request_interval < 1.0:
        parser.error("--limit must be nonnegative and --request-interval must be at least 1.0 seconds")
    print(json.dumps(run(args.manifest_dir, args.output_dir, args.limit, args.request_interval), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
