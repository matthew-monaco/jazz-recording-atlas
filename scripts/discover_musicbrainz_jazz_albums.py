#!/usr/bin/env python3
"""Discover unreviewed jazz-tagged MusicBrainz album release groups incrementally.

This creates a research queue only. Community tags are discovery signals, not
verified genre assignments; nothing here is published to the public catalogue.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://musicbrainz.org/ws/2/"
QUERY_BASE = 'tag:jazz AND primarytype:album'
START_YEAR = 1920
END_YEAR = datetime.now(timezone.utc).year


def query_for_year(year: int) -> str:
    return f"{QUERY_BASE} AND firstreleasedate:{year}"
USER_AGENT = "JazzRecordingAtlas/1.0 (https://github.com/matthew-monaco/jazz-recording-atlas)"


def request_json(url: str, interval: float = 1.1) -> dict:
    time.sleep(interval)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(6):
        try:
            with urlopen(request, timeout=60) as response:
                return json.loads(response.read())
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 5:
                detail = exc.read().decode("utf-8", errors="replace")[:1000]
                raise RuntimeError(f"MusicBrainz HTTP {exc.code}: {detail}") from exc
            retry = exc.headers.get("Retry-After")
            time.sleep(float(retry) if retry and retry.isdigit() else min(60, 2 ** attempt))
        except (URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 5:
                raise
            time.sleep(min(60, 2 ** attempt))
    raise RuntimeError("MusicBrainz request retries exhausted")


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".partial")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def discover(output_dir: Path, groups_per_run: int = 25, interval: float = 1.1) -> dict:
    queue_path = output_dir / "discovery-queue.json"
    state_path = output_dir / "discovery-state.json"
    queue = json.loads(queue_path.read_text(encoding="utf-8")) if queue_path.exists() else {
        "dataset": "musicbrainz-jazz-album-discovery-queue",
        "scope_note": "Unreviewed candidate queue. A community jazz tag is a discovery lead, not proof of genre or original-edition status.",
        "candidates": [],
    }
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {
        "query": QUERY_BASE, "year": START_YEAR, "offset": 0, "completed_search_cycles": 0
    }
    # Migrate pre-partition cursors: their offset belongs to the broad query and
    # must not be carried into the first yearly partition.
    if "year" not in state:
        state["year"] = START_YEAR
        state["offset"] = 0
        state["query"] = QUERY_BASE
    known_groups = {x.get("release_group_mbid") for x in queue["candidates"]}
    year = int(state.get("year", START_YEAR))
    if year < START_YEAR or year > END_YEAR:
        year = START_YEAR
    query = query_for_year(year)
    offset = int(state.get("offset", 0))
    params = urlencode({"query": query, "fmt": "json", "limit": min(100, groups_per_run), "offset": offset})
    results = request_json(f"{API}release-group/?{params}", interval=interval)
    groups = results.get("release-groups") or []
    total = int(results.get("count") or 0)
    added = inspected = 0
    now = datetime.now(timezone.utc).isoformat()

    failures = []
    for group in groups:
        group_id = group.get("id")
        if not group_id or group_id in known_groups:
            continue
        inspected += 1
        try:
            lookup = request_json(f"{API}release-group/{group_id}?{urlencode({'inc':'releases','fmt':'json'})}", interval=interval)
        except Exception as exc:
            failure = {"release_group_mbid": group_id, "error": f"{type(exc).__name__}: {exc}", "failed_at": now}
            failures.append(failure)
            print(f"discovery lookup failed; skipping group {group_id}: {failure['error']}", flush=True)
            continue
        releases = lookup.get("releases") or []
        official = [r for r in releases if str(r.get("status") or "").casefold() == "official" and r.get("id")]
        if not official:
            continue
        official.sort(key=lambda r: (r.get("date") or "9999", r.get("country") != "US", r.get("id") or ""))
        release = official[0]
        artist = group.get("artist-credit-phrase") or ""
        candidate = {
            "release_mbid": release["id"],
            "release_group_mbid": group_id,
            "title": group.get("title") or lookup.get("title") or "",
            "artist": artist,
            "first_release_date": group.get("first-release-date") or release.get("date"),
            "representative_release_date": release.get("date"),
            "representative_release_country": release.get("country"),
            "discovery_query": query,
            "discovered_at": now,
            "candidate_status": "unreviewed",
            "selection_note": "Earliest dated official release returned by the release-group lookup; not independently verified as the first pressing.",
            "source_url": f"https://musicbrainz.org/release-group/{group_id}",
        }
        queue["candidates"].append(candidate)
        known_groups.add(group_id)
        added += 1
        print(f"queued {candidate['title']} — {artist} ({candidate['release_mbid']})", flush=True)

    next_offset = offset + len(groups)
    cycles = int(state.get("completed_search_cycles", 0))
    next_year = year
    # MusicBrainz caps a search at 500 results total (offset + limit).
    # Partition by first-release year so the cursor can keep advancing safely.
    if not groups or next_offset >= total or next_offset >= 500:
        next_offset = 0
        next_year = START_YEAR if year >= END_YEAR else year + 1
        if next_year == START_YEAR:
            cycles += 1
    state = {
        "query": QUERY_BASE,
        "year": next_year,
        "offset": next_offset,
        "result_count_at_last_search": total,
        "completed_search_cycles": cycles,
        "last_run_at": now,
        "groups_returned": len(groups),
        "groups_inspected": inspected,
        "candidates_added": added,
        "failures": failures,
    }
    queue["updated_at"] = now
    queue["candidate_count"] = len(queue["candidates"])
    atomic_json(queue_path, queue)
    atomic_json(state_path, state)
    return {"groups_returned": len(groups), "groups_inspected": inspected, "candidates_added": added,
            "candidate_count": len(queue["candidates"]), "next_offset": next_offset, "year_searched": year, "next_year": next_year, "query": query, "failures": failures}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/musicbrainz-catalog"))
    parser.add_argument("--groups-per-run", type=int, default=25)
    parser.add_argument("--request-interval", type=float, default=1.1)
    args = parser.parse_args()
    if not 1 <= args.groups_per_run <= 100 or args.request_interval < 1.0:
        parser.error("groups-per-run must be 1..100 and request-interval at least 1.0")
    try:
        result = discover(args.output_dir, args.groups_per_run, args.request_interval)
        (args.output_dir / "discovery-last-failure.json").unlink(missing_ok=True)
    except Exception as exc:
        # Search endpoint outage: preserve a durable diagnostic and allow the
        # enclosing workflow to continue processing the existing discovery queue.
        failure = {
            "component": "musicbrainz_discovery_search",
            "error": f"{type(exc).__name__}: {exc}",
            "failed_at": datetime.now(timezone.utc).isoformat(),
            "retry_policy": "retry on the next collection cycle",
        }
        atomic_json(args.output_dir / "discovery-last-failure.json", failure)
        print(json.dumps({"discovery_status": "failed_skipped", **failure}, indent=2), flush=True)
        return 0
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
