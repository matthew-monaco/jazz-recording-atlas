#!/usr/bin/env python3
"""Deterministic, no-AI Wikipedia jazz-album importer for the experimental catalogue.

The importer reads only the supplied English Wikipedia album pages. It deliberately
fails closed when a page's structure cannot be interpreted safely.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

import mwparserfromhell
import requests

API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "JazzRecordingAtlasWikipediaImporter/1.0 (GitHub Actions; metadata import)"
DATE_PATTERN = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},\s+\d{4}\b|\b\d{1,2}\s+"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{4}\b",
    re.I,
)
DURATION_PATTERN = re.compile(r"\b\d{1,2}:\d{2}\b")

# The album article's Writer(s) column does not consistently distinguish composers
# from lyricists. These explicit, reviewable mappings cover the initial test batch.
# Unknown cases are flagged rather than guessed.
SONG_CREDITS = {
    "when lights are low": (["Benny Carter"], ["Spencer Williams"], ""),
    "tune up": (["Miles Davis"], [], "Instrumental."),
    "miles ahead": (["Miles Davis"], [], "Instrumental."),
    "smooch": (["Miles Davis", "Charles Mingus"], [], "Instrumental."),
    "four": (["Miles Davis"], [], "Instrumental."),
    "old devil moon": (["Burton Lane"], ["E.Y. Harburg"], ""),
    "blue haze": (["Miles Davis"], [], "Instrumental."),
    "solar": (["Miles Davis"], [], "Instrumental."),
    "you don't know what love is": (["Gene de Paul"], ["Don Raye"], ""),
    "i'll remember april": (
        ["Gene de Paul"], ["Don Raye", "Patricia Johnston"], ""
    ),
    "blue 'n' boogie": (
        ["Dizzy Gillespie", "Frank Paparelli"], [], "Instrumental."
    ),
    "walkin'": (["Richard Carpenter"], [], "Instrumental."),
    "airegin": (["Sonny Rollins"], [], "Instrumental."),
    "oleo": (["Sonny Rollins"], [], "Instrumental."),
    "but not for me": (["George Gershwin"], ["Ira Gershwin"], ""),
    "doxy": (["Sonny Rollins"], [], "Instrumental."),
}

LABEL_ALIASES = {
    "prestige records": "Prestige",
    "blue note records": "Blue Note",
    "atlantic records": "Atlantic",
}


class ImportProblem(Exception):
    """A page could not be safely converted into complete track records."""


def clean_markup(value: str) -> str:
    value = re.sub(r"<br\s*/?>", " ", str(value), flags=re.I)
    value = mwparserfromhell.parse(value).strip_code()
    value = value.replace("\xa0", " ").replace("\u2009", " ")
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip().strip('"“”').strip()


def normalized(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def page_title_from_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or parsed.netloc.lower() not in {
        "en.wikipedia.org", "www.en.wikipedia.org"
    }:
        raise ImportProblem("Only https://en.wikipedia.org/wiki/... URLs are accepted.")
    if not parsed.path.startswith("/wiki/"):
        raise ImportProblem("URL is not an English Wikipedia article URL (/wiki/...).")
    title = unquote(parsed.path[len("/wiki/"):]).replace("_", " ")
    if not title or ":" in title:
        raise ImportProblem("The URL does not identify a standard Wikipedia article.")
    return title


def fetch_wikitext(url: str, session: requests.Session | None = None) -> tuple[str, str]:
    title = page_title_from_url(url)
    client = session or requests.Session()
    response = client.get(
        API_URL,
        params={
            "action": "parse",
            "page": title,
            "prop": "wikitext",
            "format": "json",
            "formatversion": 2,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise ImportProblem(f"Wikipedia API: {payload['error'].get('info', 'unknown error')}")
    parsed = payload.get("parse") or {}
    wikitext = parsed.get("wikitext")
    actual_title = parsed.get("title") or title
    if not isinstance(wikitext, str) or not wikitext.strip():
        raise ImportProblem("Wikipedia returned no article wikitext.")
    return actual_title, wikitext


def section_text(wikitext: str, section_name: str) -> str:
    headings = list(re.finditer(r"^(={2,6})\s*(.*?)\s*\1\s*$", wikitext, re.M))
    wanted = normalized(section_name)
    for index, match in enumerate(headings):
        if normalized(match.group(2)) != wanted:
            continue
        level = len(match.group(1))
        end = len(wikitext)
        for following in headings[index + 1:]:
            if len(following.group(1)) <= level:
                end = following.start()
                break
        return wikitext[match.end():end]
    return ""


def album_infobox(wikitext: str):
    code = mwparserfromhell.parse(wikitext)
    for template in code.filter_templates(recursive=True):
        name = normalized(str(template.name))
        if name in {"infobox album", "infobox music album"}:
            return template
    return None


def template_value(template, names: tuple[str, ...]) -> str:
    if template is None:
        return ""
    for name in names:
        if template.has(name, ignore_empty=True):
            return clean_markup(str(template.get(name).value))
    return ""


def split_writer_names(value: str) -> list[str]:
    value = value.replace("<br />", ",").replace("<br>", ",").replace("<br/>", ",")
    parts = [clean_markup(part) for part in re.split(r",|;|\n", value)]
    return [part for part in parts if part and normalized(part) not in {"n a", "na", "none"}]


def split_table_cells(value: str) -> list[str]:
    # Track tables in the target pages use standard MediaWiki || cell separators.
    return [part.strip() for part in re.split(r"\s*\|\|\s*", value.strip())]


def parse_track_tables(track_section: str) -> list[dict]:
    tables = list(re.finditer(r"\{\|(.*?)\|\}", track_section, re.S))
    tracks: list[dict] = []
    for table_match in tables:
        before = track_section[:table_match.start()]
        side_matches = list(re.finditer(r"\bSide\s+(one|two|three|four|[1-4])\b", before, re.I))
        side = side_matches[-1].group(1).lower() if side_matches else ""
        side = {"1": "one", "2": "two", "3": "three", "4": "four"}.get(side, side)
        rows: list[list[str]] = []
        current: list[str] = []
        for raw_line in table_match.group(1).splitlines():
            line = raw_line.strip()
            if line.startswith("|-"):
                if current:
                    rows.append(current)
                    current = []
                continue
            if line.startswith("!"):
                if current:
                    rows.append(current)
                    current = []
                header_text = line[1:]
                current = split_table_cells(re.sub(r"!!", "||", header_text))
                continue
            if line.startswith("|") and not line.startswith("|}"):
                cell_text = line[1:].strip()
                # Remove optional cell attributes before the first content pipe.
                if re.match(r"(?:style|class|scope|rowspan|colspan)\s*=", cell_text, re.I):
                    cell_text = re.sub(r"^[^|]*\|", "", cell_text, count=1)
                cells = split_table_cells(cell_text)
                if current and line.startswith("|") and len(cells) > 1:
                    current.extend(cells)
                elif current:
                    current.extend(cells)
                else:
                    current = cells
        if current:
            rows.append(current)

        headers = []
        for row in rows:
            cleaned = [clean_markup(cell).lower() for cell in row]
            if any("title" in cell for cell in cleaned) and any(
                "length" in cell or "duration" in cell for cell in cleaned
            ):
                headers = cleaned
                break
        if not headers:
            continue

        def col_index(words: tuple[str, ...], fallback: int) -> int:
            for i, header in enumerate(headers):
                if any(word in header for word in words):
                    return i
            return fallback

        title_i = col_index(("title",), 1)
        writer_i = col_index(("writer", "composer", "songwriter"), 2)
        duration_i = col_index(("length", "duration"), len(headers) - 1)
        number_i = col_index(("no.", "number", "track"), 0)

        for row in rows:
            if row is headers:
                continue
            cleaned = [clean_markup(cell) for cell in row]
            if max(title_i, writer_i, duration_i) >= len(cleaned):
                continue
            title = cleaned[title_i].strip()
            duration_match = DURATION_PATTERN.search(cleaned[duration_i])
            if not title or not duration_match:
                continue
            number_match = re.search(r"\d+", cleaned[number_i]) if number_i < len(cleaned) else None
            local_number = int(number_match.group()) if number_match else None
            writers = split_writer_names(cleaned[writer_i]) if writer_i < len(cleaned) else []
            tracks.append({
                "track_name": title,
                "track_duration": duration_match.group(),
                "writers": writers,
                "side": side,
                "side_number": local_number,
                "album_number": len(tracks) + 1,
            })
    if not tracks:
        tracks = parse_bullet_track_listing(track_section)
    if not tracks:
        raise ImportProblem("Could not find a recognizable track-listing table or supported bullet list.")
    return tracks


def parse_bullet_track_listing(track_section: str) -> list[dict]:
    tracks: list[dict] = []
    side = ""
    pattern = re.compile(
        r"""^\*\s*["“](?P<title>.+?)["”]\s*(?:\[(?P<annotation>.*?)\])?"
        r"\s*\((?P<writers>.*?)\)\s*[-–—]\s*(?P<duration>\d{1,2}:\d{2})\s*$"""
    )
    for line in track_section.splitlines():
        side_match = re.search(r"\bSide\s+(one|two|three|four|[1-4])\b", line, re.I)
        if side_match:
            side = side_match.group(1).lower()
            side = {"1": "one", "2": "two", "3": "three", "4": "four"}.get(side, side)
        match = pattern.match(line.strip())
        if not match:
            continue
        title = clean_markup(match.group("title"))
        annotation = clean_markup(match.group("annotation") or "")
        if annotation:
            title = f"{title} [{annotation}]"
        tracks.append({
            "track_name": title,
            "track_duration": match.group("duration"),
            "writers": split_writer_names(match.group("writers")),
            "side": side,
            "side_number": None,
            "album_number": len(tracks) + 1,
        })
    return tracks


def parse_recording_dates(value: str) -> list[str]:
    plain = clean_markup(value)
    return DATE_PATTERN.findall(plain)


def parse_recording_date_map(value: str) -> dict[int, str]:
    mapping: dict[int, str] = {}
    plain = clean_markup(value)
    for match in DATE_PATTERN.finditer(plain):
        date = match.group()
        tail = plain[match.end():match.end() + 55]
        track_match = re.match(r"\s*\(\s*#?tracks?\s+([^)]+)\)", tail, re.I)
        if not track_match:
            track_match = re.match(r"\s*\(\s*#?([0-9, &–—-]+)\)", tail)
        if track_match:
            for number in parse_number_expression(track_match.group(1)):
                mapping[number] = date
    return mapping


def recording_date_for_track(dates: list[str], track: dict, date_map: dict[int, str] | None = None) -> str:
    if date_map and track["album_number"] in date_map:
        return date_map[track["album_number"]]
    if not dates:
        return "CATEGORY RECORDING DATE NOT FOUND"
    if len(dates) == 1:
        return dates[0]
    side_order = {"one": 0, "two": 1, "three": 2, "four": 3}
    side = track.get("side", "")
    if side in side_order:
        index = side_order[side]
        return dates[index] if index < len(dates) else "CATEGORY RECORDING DATE NOT FOUND"
    return "CATEGORY RECORDING DATE NOT FOUND"


def parse_number_expression(value: str) -> set[int]:
    value = re.sub(r"\btracks?\b|#", "", value, flags=re.I)
    value = value.replace("–", "-").replace("—", "-")
    result: set[int] = set()
    for part in re.split(r",|&|and", value):
        part = part.strip()
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if match:
            start, end = map(int, match.groups())
            result.update(range(min(start, end), max(start, end) + 1))
        elif part.isdigit():
            result.add(int(part))
    return result


def parse_personnel(wikitext: str) -> tuple[list[dict], bool]:
    body = section_text(wikitext, "Personnel")
    if not body:
        return [], False
    personnel: list[dict] = []
    has_scoped_credits = False
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("*"):
            continue
        text = clean_markup(stripped.lstrip("*").strip())
        parts = re.split(r"\s+[–—]\s+|\s+-\s+", text, maxsplit=1)
        if len(parts) != 2:
            continue
        name_text, role_and_notes = parts
        instrument = clean_markup(re.sub(r"\([^()]*\)", "", role_and_notes)).strip(" ,;")
        if not instrument:
            continue
        # Some articles group several players under one instrument:
        # "Donald Byrd (tracks 1–6), Bill Hardman (track 7) – trumpet".
        name_parts = re.split(r",\s*(?=[A-Z][^,]*\((?:tracks?|side)\b)", name_text)
        for name_part in name_parts:
            name_note = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", name_part.strip())
            name = clean_markup(name_note.group(1) if name_note else name_part)
            note_parts = list(re.findall(r"\(([^()]*)\)", role_and_notes))
            if name_note:
                note_parts.append(name_note.group(2))
            note = " ".join(note_parts)
            if not name:
                continue
            if note:
                has_scoped_credits = True
            side_match = re.search(r"\bside\s+(one|two|three|four|[1-4])\b", note, re.I)
            side = side_match.group(1).lower() if side_match else ""
            side = {"1": "one", "2": "two", "3": "three", "4": "four"}.get(side, side)
            number_text = note[side_match.end():].lstrip(" ,:") if side_match else note
            numbers = parse_number_expression(number_text) if re.search(r"\d", number_text) else set()
            personnel.append({
                "name": name,
                "instrument": instrument[:1].lower() + instrument[1:],
                "side": side,
                "numbers": sorted(numbers),
                "has_assignment": bool(side or numbers),
            })
    return personnel, has_scoped_credits
def personnel_for_track(roster: list[dict], track: dict) -> list[dict]:
    result = []
    for person in roster:
        if person["side"] and person["side"] != track.get("side"):
            continue
        if person["numbers"]:
            number = track["side_number"] if person["side"] else track["album_number"]
            if number not in person["numbers"]:
                continue
        result.append({"name": person["name"], "instrument": person["instrument"]})
    return result


def credits_for_track(track_name: str, writers: list[str]) -> tuple[str, str, str]:
    override = SONG_CREDITS.get(normalized(track_name))
    if override:
        composers, lyricists, note = override
        return (
            "; ".join(composers) if composers else "CATEGORY COMPOSER NOT FOUND",
            "; ".join(lyricists) if lyricists else "NOT APPLICABLE",
            note,
        )
    composer = "; ".join(writers) if writers else "CATEGORY COMPOSER NOT FOUND"
    lyricist = "CATEGORY LYRICIST NOT FOUND"
    return composer, lyricist, (
        "Wikipedia lists writer(s) but does not distinguish composer and lyricist; "
        "credit roles require review."
    )


def parse_album(url: str, title: str, wikitext: str) -> list[dict]:
    info = album_infobox(wikitext)
    if info is None:
        raise ImportProblem("No recognizable album infobox was found.")
    album_title = template_value(info, ("name", "album"))
    if not album_title:
        headings = mwparserfromhell.parse(wikitext).filter_headings()
        album_title = clean_markup(str(headings[0].title)) if headings else title
    artist = template_value(info, ("artist", "artists"))
    released = template_value(info, ("released", "release_date"))
    release_year_match = re.search(r"\b(?:19|20)\d{2}\b", released)
    release_year = release_year_match.group() if release_year_match else "CATEGORY RELEASE YEAR NOT FOUND"
    label = template_value(info, ("label", "record_label"))
    label = LABEL_ALIASES.get(label.lower(), label) if label else ""
    if not label:
        label = "CATEGORY RECORD LABEL NOT FOUND"
    recorded_raw = ""
    for field in ("recorded", "recording_date"):
        if info.has(field, ignore_empty=True):
            recorded_raw = str(info.get(field).value)
            break
    dates = parse_recording_dates(recorded_raw)
    date_map = parse_recording_date_map(recorded_raw)

    track_section = section_text(wikitext, "Track listing")
    if not track_section:
        raise ImportProblem("No Track listing section was found.")
    tracks = parse_track_tables(track_section)
    roster, scoped = parse_personnel(wikitext)
    if not roster:
        roster_status = "Wikipedia personnel list could not be parsed; manual review required"
    elif scoped:
        roster_status = (
            "Wikipedia provides side/track assignments for some personnel; "
            "unscoped personnel are treated as album-wide credits"
        )
    else:
        roster_status = (
            "Wikipedia provides a single album personnel list, not separate "
            "track-specific assignments"
        )

    if not artist:
        artist = "CATEGORY ALBUM ARTIST NOT FOUND"
    source_url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
    records = []
    for track in tracks:
        composer, lyricist, role_note = credits_for_track(track["track_name"], track["writers"])
        personnel = personnel_for_track(roster, track)
        if personnel:
            scope = (
                "Track-level personnel from Wikipedia side/track assignments"
                if scoped else "Album-level personnel as listed on Wikipedia; track-specific assignments not specified"
            )
            status = roster_status
        else:
            scope = "CATEGORY PERSONNEL SCOPE NOT FOUND"
            status = "CATEGORY PERSONNEL NOT FOUND; manual review required"
        extra_notes = role_note
        if not extra_notes and lyricist == "NOT APPLICABLE":
            extra_notes = "Instrumental."
        if extra_notes and role_note and lyricist == "NOT APPLICABLE":
            extra_notes += " Instrumental."
        record = {
            "track_name": track["track_name"],
            "track_duration": track["track_duration"],
            "album_artist": artist,
            "album_title": album_title or "CATEGORY ALBUM TITLE NOT FOUND",
            "release_year": release_year,
            "record_label": label,
            "personnel": personnel,
            "personnel_scope": scope,
            "personnel_status": status,
            "composer": composer,
            "lyricist": lyricist,
            "recording_date": recording_date_for_track(dates, track, date_map),
            "note": "",
            "extra_notes": extra_notes,
            "source_url": source_url,
        }
        records.append(record)
    validate_album(records, url)
    return records


def validate_album(records: list[dict], url: str) -> None:
    if not records:
        raise ImportProblem("No track records were produced.")
    first = records[0]
    for key in ("album_title", "album_artist", "release_year", "record_label"):
        if not first.get(key) or first[key].startswith("CATEGORY "):
            raise ImportProblem(f"Required album field is missing: {key}")
    seen = set()
    for index, record in enumerate(records, start=1):
        if not record.get("track_name") or not DURATION_PATTERN.fullmatch(record.get("track_duration", "")):
            raise ImportProblem(f"Track {index} has a missing name or invalid duration.")
        key = normalized(record["track_name"])
        if key in seen:
            raise ImportProblem(f"Duplicate track title in article: {record['track_name']}")
        seen.add(key)
        if not record.get("personnel"):
            raise ImportProblem(f"Track {index} has no parseable personnel; refusing partial album import.")
        if record["composer"].startswith("CATEGORY "):
            raise ImportProblem(f"Track {index} has no parseable writer/composer credit.")
    # Keep the exact user-supplied Wikipedia URL, including its original spelling.
    for record in records:
        record["source_url"] = url


def existing_album_keys(data: dict) -> set[tuple[str, str, str]]:
    keys = set()
    for track in data.get("tracks", []):
        keys.add((
            normalized(track.get("source_url", "")),
            normalized(track.get("album_title", "")),
            normalized(track.get("album_artist", "")),
        ))
    return keys


def import_urls(urls: list[str], tracks_path: Path, dry_run: bool = False) -> dict:
    data = json.loads(tracks_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
        raise ImportProblem(f"{tracks_path} is not a valid catalogue with a tracks array.")
    results = []
    additions = []
    known = existing_album_keys(data)
    session = requests.Session()
    for url in urls:
        url = url.strip()
        if not url:
            continue
        try:
            title = page_title_from_url(url)
            canonical_source = normalized(f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}")
            # A page already represented in the catalogue is a duplicate even if the
            # source URL used a different underscore/space spelling.
            if any(key[0] == canonical_source for key in known):
                results.append({"url": url, "status": "duplicate", "message": "Album source already exists in tracks.json."})
                continue
            actual_title, wikitext = fetch_wikitext(url, session)
            records = parse_album(url, actual_title, wikitext)
            album_key = (
                normalized(url),
                normalized(records[0]["album_title"]),
                normalized(records[0]["album_artist"]),
            )
            if album_key in known:
                results.append({"url": url, "status": "duplicate", "message": "Album already exists in tracks.json."})
                continue
            additions.extend(records)
            known.add(album_key)
            results.append({
                "url": url,
                "status": "ready",
                "album": records[0]["album_title"],
                "track_count": len(records),
                "warnings": sum(
                    1 for item in records
                    if "requires review" in item.get("extra_notes", "").lower()
                    or "CATEGORY " in item.get("lyricist", "")
                ),
            })
        except (ImportProblem, requests.RequestException, ValueError, KeyError) as exc:
            results.append({"url": url, "status": "failed", "message": str(exc)})
    if additions and not dry_run:
        data["tracks"].extend(additions)
        tracks_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "dry_run": dry_run,
        "requested": len([url for url in urls if url.strip()]),
        "new_tracks": len(additions),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urls", help="Newline-separated Wikipedia URLs.")
    parser.add_argument("--urls-file", type=Path, help="Read URLs from a text file.")
    parser.add_argument("--tracks", type=Path, default=Path("public/new-test/tracks.json"))
    parser.add_argument("--report", type=Path, default=Path("wikipedia-import-report.json"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    raw_urls = args.urls or ""
    if args.urls_file:
        raw_urls += "\n" + args.urls_file.read_text(encoding="utf-8")
    urls = [line.strip() for line in raw_urls.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not urls:
        parser.error("Provide at least one URL using --urls or --urls-file.")

    try:
        report = import_urls(urls, args.tracks, dry_run=args.dry_run)
    except (ImportProblem, OSError, json.JSONDecodeError) as exc:
        print(f"Importer stopped: {exc}", file=sys.stderr)
        return 2
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    failed = sum(1 for result in report["results"] if result["status"] == "failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
