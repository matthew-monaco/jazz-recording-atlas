#!/usr/bin/env python3
"""Import targeted public BRIAN discography reports as reviewable session evidence.

The importer never promotes BRIAN facts to verified credits or canonical recording
dates. Session-wide personnel remain session-scoped; only exact-title matches with
an existing credited musician overlap are linked as candidate recording evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest_musicbrainz import stable_id

SOURCE_ID = "brian-session-discography"
SOURCE_URL = "https://jazzdiscography.com/"
USER_AGENT = "JazzRecordingAtlas/0.1 (targeted public discography research; https://github.com/matthew-monaco/jazz-recording-atlas)"
ALLOWED_HOSTS = {"jazzdiscography.com", "www.jazzdiscography.com", "artfarmer.org", "www.artfarmer.org"}
SPECULATIVE_TERMS = ("speculative", "probable", "possibly", "may be", "uncertain", "approximate", "unknown", "ca.")


class VisibleText(HTMLParser):
    """Convert a report page to conservative text lines without retaining page markup."""

    BLOCK_TAGS = {"p", "div", "br", "tr", "td", "th", "li", "h1", "h2", "h3", "h4", "hr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def lines(self) -> list[str]:
        text = html.unescape("".join(self.parts)).replace("\xa0", " ")
        result = []
        for line in text.splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            if line:
                result.append(line)
        return result



class AnchorLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == 'a':
            self._href = dict(attrs).get('href')
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == 'a' and self._href is not None:
            self.links.append((' '.join(''.join(self._text).split()), self._href))
            self._href = None
            self._text = []


def intro_url_from_html(document: str, report_url: str) -> str | None:
    parser = AnchorLinks()
    parser.feed(document)
    for text, href in parser.links:
        label = text.casefold()
        if 'intro' not in label or not any(word in label for word in ('back', 'return', 'introduction')):
            continue
        candidate = urljoin(report_url, href)
        parsed = urlparse(candidate)
        if parsed.scheme == 'https' and parsed.hostname in ALLOWED_HOSTS and candidate != report_url:
            return candidate
    return None


def parse_intro_metadata(lines: list[str], intro_url: str | None = None) -> dict:
    metadata = {'introUrl': intro_url, 'bibliography': []}
    in_sources = False
    for line in lines:
        lower = line.casefold()
        if lower.startswith('compiled by:') or lower.startswith('compiled by '):
            metadata['compiler'] = line.split(':', 1)[1].strip() if ':' in line else line[len('Compiled by '):].strip()
        elif lower.startswith('compiled and maintained by'):
            metadata['compiler'] = line.split('by', 1)[1].strip()
        elif lower.startswith('edited by:') or lower.startswith('edited by '):
            metadata['editor'] = line.split(':', 1)[1].strip() if ':' in line else line[len('Edited by '):].strip()
        elif lower.startswith('first published'):
            metadata['firstPublished'] = line.split('-', 1)[1].strip() if '-' in line else line
        elif lower.startswith('primary sources:'):
            metadata['primarySources'] = line.split(':', 1)[1].strip()
        elif lower.startswith('online sources:'):
            metadata['onlineSources'] = line.split(':', 1)[1].strip()
        elif lower.startswith('sources:'):
            in_sources = True
            remainder = line.split(':', 1)[1].strip()
            if remainder:
                metadata['bibliography'].append(remainder)
        elif in_sources and any(token in lower for token in ('discography links', 'category links', 'thanks to contributors')):
            in_sources = False
        elif in_sources:
            metadata['bibliography'].append(line)
    metadata['bibliography'] = metadata['bibliography'][:20]
    return {key: value for key, value in metadata.items() if value not in (None, [], '')}

def html_to_lines(document: str) -> list[str]:
    parser = VisibleText()
    parser.feed(document)
    parser.close()
    return parser.lines()


def normalize(value: str | None) -> str:
    import unicodedata
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9]+", value))


def date_precision(raw: str | None) -> str:
    if not raw:
        return "unknown"
    value = raw.strip().lower()
    if re.match(r"^(?:ca\.?|circa|approx\.?)\s*", value):
        return "unknown"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value):
        return "day"
    if re.fullmatch(r"\d{1,2}/\d{4}", value):
        return "month"
    if re.fullmatch(r"\d{4}", value):
        return "year"
    if re.fullmatch(r"[a-z]+\s+\d{4}", value):
        return "month"
    if re.fullmatch(r"[a-z]+\s+\d{1,2},?\s+\d{4}", value):
        return "day"
    return "unknown"


def date_iso(raw: str | None) -> str | None:
    if not raw:
        return None
    value = raw.strip()
    if re.match(r"^(?:ca\.|circa|approx\.?)\s*", value, re.I):
        return None
    for fmt in ("%m/%d/%Y", "%m/%Y", "%B %d, %Y", "%B %d %Y", "%B %Y", "%b %d, %Y", "%b %Y", "%Y"):
        try:
            parsed = datetime.strptime(value.replace("ca.", "").strip(), fmt)
            return parsed.strftime("%Y-%m-%d" if "%d" in fmt or "%m/%d" in fmt else "%Y-%m" if "%m" in fmt or "%B" in fmt or "%b" in fmt else "%Y")
        except ValueError:
            continue
    return None


def parse_duration(body: str) -> int | None:
    match = re.search(r"\s[-–]\s*(\d{1,2}):(\d{2})(?!\d)", body)
    if not match:
        return None
    minutes, seconds = int(match.group(1)), int(match.group(2))
    if seconds >= 60:
        return None
    return (minutes * 60 + seconds) * 1000


def parse_performance_line(line: str) -> dict | None:
    match = re.match(r"^([a-z]{1,2})\.\s*\|\s*(.*?)\s*\|\s*(.*)$", line, re.I)
    if not match:
        return None
    position, matrix, body = match.groups()
    duration = parse_duration(body)
    title_part = re.split(r"\s[-–]\s*\d{1,2}:\d{2}(?!\d)", body, maxsplit=1)[0].strip()
    if "/ arr:" in title_part:
        title_part = title_part.split("/ arr:", 1)[0].strip()
    composer = None
    # A trailing parenthetical is usually the composer when it follows a duration,
    # or is the final parenthetical before an arrangement note.
    after_duration = re.search(r"\s[-–]\s*\d{1,2}:\d{2}[^()]*\(([^()]*)\)\s*$", body)
    if after_duration:
        composer = after_duration.group(1).strip() or None
    # Do not strip a lone parenthetical from a title: it may identify a
    # distinct take, alternate title, or subtitle rather than a composer.
    # Keep it in the source title so matching fails closed if uncertain.
    title = re.sub(r"\s+", " ", title_part).strip(" -–")
    return {
        "track_position": position.lower(),
        "matrix_text": matrix.strip(),
        "source_track_title": title or body.strip(),
        "duration_ms": duration,
        "composer_text": composer,
        "raw_line": line,
    }


def parse_report_lines(lines: list[str], source_url: str, report_metadata: dict | None = None) -> list[dict]:
    sessions: list[dict] = []
    current = None
    last_track = None

    def finish():
        nonlocal current
        if current and current.get("tracks"):
            # Some BRIAN pages are gigographies and include unrecorded live
            # engagements. The Atlas is recording-first: exclude sessions
            # explicitly marked as having no known recording.
            if "[no known recording]" in (current.get("label") or "").casefold():
                current = None
                return
            current["source_url"] = source_url
            current["report_metadata"] = report_metadata or {}
            current["source_locator"] = f"session-{len(sessions) + 1}"
            current["confidence"] = "low" if any(
                term in " ".join(current.get("notes", [])).casefold()
                for term in SPECULATIVE_TERMS
            ) else "medium"
            sessions.append(current)
        current = None

    for line_number, line in enumerate(lines, start=1):
        if re.match(r"^Date\s*:", line, re.I):
            finish()
            current = {
                "date_raw": line.split(":", 1)[1].strip(),
                "date": date_iso(line.split(":", 1)[1].strip()),
                "date_precision": date_precision(line.split(":", 1)[1].strip()),
                "location": None,
                "label": None,
                "leader": None,
                "personnel_raw": None,
                "tracks": [],
                "notes": [],
                "line_start": line_number,
            }
            last_track = None
            continue
        if current is None:
            continue
        if line.startswith("Location:"):
            current["location"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("Label:"):
            current["label"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("Source:"):
            current["notes"].append(line)
            continue
        if line.startswith("All titles on:"):
            current["notes"].append(line)
            # This release list applies to the session as a whole, not just
            # the most recently parsed performance.
            last_track = None
            continue

        track = parse_performance_line(line)
        if track:
            track["line_number"] = line_number
            current["tracks"].append(track)
            last_track = track
            continue

        if current.get("personnel_raw") is None and not current["tracks"]:
            # First non-metadata line in a session is the roster line.
            if not line.startswith(("Date:", "Location:", "Label:", "Discography Links")):
                current["personnel_raw"] = line
                leader_match = re.search(r"([^,;()]+?)\s*\(ldr\)", line, re.I)
                if leader_match:
                    current["leader"] = leader_match.group(1).strip()
                continue

        # Preserve release/issue continuation lines with the preceding
        # performance. Roster annotations and general source notes stay at
        # session scope; they are never attached to one arbitrary track.
        if last_track and re.search(r"\b(?:LP|CD|EP|45|78|Cassette|Digital)\b", line, re.I):
            last_track.setdefault("issue_text", []).append(line)
        else:
            current["notes"].append(line)
    finish()
    return sessions


def extract_personnel_names(raw: str | None) -> set[str]:
    if not raw:
        return set()
    names = set()
    for match in re.finditer(r"([^,;()]+?)\s*\(([^()]*)\)", raw):
        name = match.group(1).strip()
        if len(name.split()) >= 2 and normalize(name) not in {"unknown", "various"}:
            names.add(normalize(name))
    return names


def register_source(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            SOURCE_ID,
            "BRIAN-published session discographies",
            "discography",
            SOURCE_URL,
            "No blanket open data licence identified",
            SOURCE_URL,
            "Attribute the named discographer and the specific report URL.",
            "Targeted public report pages from independent compilers using BRIAN. Attribute each report's named compiler and host URL. Import factual leads as candidate evidence; no wholesale page mirroring. Session-wide personnel are not assumed to apply to every track.",
        ),
    )


def candidate_recording_matches(
    db: sqlite3.Connection, title: str, session_year: str | None, personnel_names: set[str]
) -> list[tuple[str, int]]:
    # Exact title matching only. Never discard parenthetical take/subtitle
    # information to force a match to a different performance.
    title_keys = {normalize(title)}
    if not any(title_keys):
        return []

    rows = db.execute(
        f"SELECT id,canonical_title,recording_date FROM recording WHERE lower(canonical_title) IS NOT NULL"
    ).fetchall()
    candidates = []
    for recording_id, canonical_title, recording_date in rows:
        if normalize(canonical_title) not in title_keys:
            continue
        if session_year and recording_date and recording_date[:4].isdigit() and recording_date[:4] != session_year:
            continue
        credited_names = set()
        for (person_id,) in db.execute(
            "SELECT person_id FROM recording_credit WHERE recording_id=? AND credit_type='performer'",
            (recording_id,),
        ):
            row = db.execute("SELECT canonical_name FROM person WHERE id=?", (person_id,)).fetchone()
            if row and normalize(row[0]):
                credited_names.add(normalize(row[0]))
            for (alias,) in db.execute("SELECT alias FROM person_alias WHERE person_id=?", (person_id,)):
                credited_names.add(normalize(alias))
        overlap = len(credited_names & personnel_names)
        if overlap:
            candidates.append((recording_id, overlap))
    candidates.sort(key=lambda item: (-item[1], item[0]))
    return candidates


def add_assertion(
    db: sqlite3.Connection, recording_id: str, field: str, value: str,
    source_url: str, locator: str, confidence: str, notes: str,
) -> None:
    assertion_id = stable_id(
        f"brian-assertion:{field}",
        f"{recording_id}:{source_url}:{locator}:{value}",
    )
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
         source_locator,confidence,assertion_status,notes)
        VALUES(?,?,?,?,?,?,?,?,?,'candidate',?)""",
        (assertion_id, "recording", recording_id, field, value, SOURCE_ID,
         source_url, locator, confidence, notes),
    )


def import_sessions(db: sqlite3.Connection, sessions: list[dict]) -> dict:
    register_source(db)
    stats = {"sessions": 0, "tracks": 0, "candidate_links": 0, "unmatched_tracks": 0, "assertions": 0}
    for session in sessions:
        session_id = stable_id("recording-session", f"{SOURCE_ID}:{session['source_url']}:{session['source_locator']}")
        db.execute(
            """INSERT OR IGNORE INTO recording_session
            (id,source_id,source_url,source_locator,leader,session_date,
             session_date_precision,location,label,personnel_raw,notes_raw,report_metadata,confidence)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                session_id, SOURCE_ID, session["source_url"], session["source_locator"],
                session.get("leader"), session.get("date"), session.get("date_precision", "unknown"),
                session.get("location"), session.get("label"), session.get("personnel_raw"),
                json.dumps(session.get("notes", []), ensure_ascii=False),
                json.dumps(session.get("report_metadata", {}), ensure_ascii=False),
                session.get("confidence", "low"),
            ),
        )
        stats["sessions"] += 1
        roster = extract_personnel_names(session.get("personnel_raw"))
        session_year = (session.get("date") or "")[:4] or None
        for track in session["tracks"]:
            matches = candidate_recording_matches(
                db, track["source_track_title"], session_year, roster
            )
            # Repeated song titles remain ambiguous even when one roster overlaps more.
            selected = matches[0] if len(matches) == 1 else None
            recording_id = selected[0] if selected else None
            match_status = "candidate" if selected else "needs_review" if matches else "unmatched"
            rationale = (
                f"Exact normalized title plus {selected[1]} overlapping credited session musician(s); "
                "date year does not conflict."
                if selected else
                "Exact title candidates were ambiguous; review manually."
                if matches else
                "No exact title plus existing credited-musician overlap; not auto-linked."
            )
            track_id = stable_id(
                "recording-session-track",
                f"{session_id}:{track.get('track_position')}:{track['source_track_title']}",
            )
            db.execute(
                """INSERT OR IGNORE INTO recording_session_track
                (id,session_id,recording_id,source_track_title,track_position,
                 source_locator,source_duration_ms,composer_text,performance_notes,
                 match_status,match_rationale,matrix_text,issue_text)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    track_id, session_id, recording_id, track["source_track_title"],
                    track.get("track_position"),
                    f"{session['source_locator']}:line-{track.get('line_number')}",
                    track.get("duration_ms"), track.get("composer_text"),
                    json.dumps(track.get("performance_notes", []), ensure_ascii=False),
                    match_status, rationale, track.get("matrix_text"),
                    json.dumps(track.get("issue_text", []), ensure_ascii=False),
                ),
            )
            stats["tracks"] += 1
            if selected:
                stats["candidate_links"] += 1
                if session.get("date") and session.get("date_precision") != "unknown":
                    add_assertion(
                        db, recording_id, "recording_date", session["date"],
                        session["source_url"], session["source_locator"],
                        session.get("confidence", "low"),
                        "Candidate session date from a BRIAN-published discography. "
                        "Not accepted automatically; verify the report's cited sources and date scope.",
                    )
                    stats["assertions"] += 1
                if session.get("location"):
                    add_assertion(
                        db, recording_id, "recording_location", session["location"],
                        session["source_url"], session["source_locator"],
                        session.get("confidence", "low"),
                        "Candidate recording location from a BRIAN-published discography. "
                        "Session-scoped evidence; verify against the report's cited sources.",
                    )
                    stats["assertions"] += 1
            else:
                stats["unmatched_tracks"] += 1
    db.commit()
    return stats


def fetch_report(url: str, session: requests.Session, delay: float = 1.0) -> list[dict]:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"Only curated HTTPS report URLs on approved BRIAN hosts are allowed: {url}")
    response = session.get(url, timeout=(15, 90), allow_redirects=False)
    if 300 <= response.status_code < 400:
        raise ValueError(f"Redirect not followed for source-policy safety: {response.status_code}")
    response.raise_for_status()
    final_host = urlparse(response.url).hostname
    if final_host not in ALLOWED_HOSTS:
        raise ValueError(f"Response host is outside the approved source allowlist: {final_host}")
    report_lines = html_to_lines(response.text)
    metadata = {}
    for line in report_lines[:30]:
        if line.casefold().startswith("generated on"):
            metadata["generatedOn"] = line.split(":", 1)[1].strip() if ":" in line else line[len("Generated on "):].strip()
    intro_url = intro_url_from_html(response.text, url)
    if intro_url:
        time.sleep(max(0.0, delay))
        try:
            intro_response = session.get(intro_url, timeout=(15, 60), allow_redirects=False)
            if 300 <= intro_response.status_code < 400:
                raise ValueError(f"Intro redirect not followed: {intro_response.status_code}")
            intro_response.raise_for_status()
            if urlparse(intro_response.url).hostname not in ALLOWED_HOSTS:
                raise ValueError("Intro page response host is outside the approved allowlist")
            metadata = parse_intro_metadata(html_to_lines(intro_response.text), intro_url)
        except (requests.RequestException, ValueError) as exc:
            metadata = {"introUrl": intro_url, "introFetchError": str(exc)}
    return parse_report_lines(report_lines, url, metadata)


def iter_urls(path: str) -> list[str]:
    urls = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if value and not value.startswith("#"):
            urls.append(value)
    return list(dict.fromkeys(urls))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(ROOT / "data" / "brian-discography-seeds.txt"))
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--status-output", help="Optional JSON file recording source availability and import counts.")
    parser.add_argument("--allow-network", action="store_true", help="Explicitly authorize requests to curated BRIAN report hosts.")
    args = parser.parse_args()
    if not args.allow_network:
        status = {"source": SOURCE_ID, "status": "disabled", "pagesRequested": 0, "pagesRetrieved": 0, "sessionsParsed": 0, "tracksParsed": 0, "interpretation": "Network access is disabled by default until source-owner permission is confirmed.", "observedAt": datetime.now(timezone.utc).isoformat()}
        if args.status_output:
            Path(args.status_output).write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print("BRIAN import disabled: no network request made.")
        return
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    all_sessions = []
    urls = iter_urls(args.input)
    failures = []
    for index, url in enumerate(urls):
        try:
            parsed = fetch_report(url, session, args.delay)
            print(f"BRIAN: {url}: {len(parsed)} sessions parsed.")
            if not parsed:
                print(f"BRIAN: {url}: no parseable sessions; treat as parser/source-format review, not a no-result.")
            all_sessions.extend(parsed)
        except (requests.RequestException, ValueError) as exc:
            failures.append({"url": url, "error": str(exc)})
            print(f"BRIAN: source unavailable or invalid ({url}): {exc}", file=sys.stderr)
        if index + 1 < len(urls):
            time.sleep(max(0.0, args.delay))
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        stats = import_sessions(db, all_sessions)
    stats["unavailable_sources"] = failures
    status = {
        "source": SOURCE_ID,
        "pagesRequested": len(urls),
        "pagesUnavailable": len(failures),
        "pagesRetrieved": len(urls) - len(failures),
        "sessionsParsed": stats["sessions"],
        "tracksParsed": stats["tracks"],
        "candidateLinks": stats["candidate_links"],
        "unavailableSources": failures,
        "status": "blocked" if urls and len(failures) == len(urls) else "partial" if failures else "parser_review" if stats["sessions"] == 0 else "retrieved",
        "interpretation": "Unavailable pages are not evidence that metadata is absent; zero parsed sessions may indicate access restrictions or parser drift.",
        "observedAt": datetime.now(timezone.utc).isoformat(),
    }
    if args.status_output:
        Path(args.status_output).write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print("BRIAN import: " + json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()
