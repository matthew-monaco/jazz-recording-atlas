"""Evidence-weighted cross-source recording matching with explicit take protection."""
from __future__ import annotations
import re
import unicodedata
from difflib import SequenceMatcher

TAKE_RE = re.compile(r"\b(?:take|tk)\s*[-#:]?\s*(\d+|[a-z])\b", re.I)
ALT_RE = re.compile(r"\b(?:alternate|alt\.?|false)\s+take\b", re.I)
LIVE_RE = re.compile(r"\b(live|in concert|broadcast|radio session)\b", re.I)
STUDIO_RE = re.compile(r"\b(studio)\b", re.I)

def normalize(value):
    if not value: return ""
    value = unicodedata.normalize("NFKD", str(value))
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\\s*\\(\\d+\\)\\s*$", "", value)
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))

def take_identity(value):
    text = str(value or "")
    match = TAKE_RE.search(text)
    return (match.group(1).casefold() if match else None,
            bool(ALT_RE.search(text)) or bool(re.search(r"\balt\.?\b", text, re.I)))

def title_core(value):
    text = TAKE_RE.sub(" ", str(value or ""))
    text = ALT_RE.sub(" ", text)
    text = re.sub(r"\balt\.?\b", " ", text, flags=re.I)
    return normalize(text)

def title_similarity(left, right):
    a, b = title_core(left), title_core(right)
    if not a or not b: return 0.0
    seq = SequenceMatcher(None, a, b).ratio()
    at, bt = set(a.split()), set(b.split())
    overlap = len(at & bt) / max(1, len(at | bt))
    return max(seq, overlap)

def version_conflict(left, right):
    a, b = str(left or "").casefold(), str(right or "").casefold()
    return ((bool(LIVE_RE.search(a)) and bool(STUDIO_RE.search(b))) or
            (bool(LIVE_RE.search(b)) and bool(STUDIO_RE.search(a))))

def duration_score(left, right):
    if left in (None, "", 0) or right in (None, "", 0): return 0.5
    try: delta = abs(float(left)-float(right)) / max(float(left),float(right))
    except (TypeError,ValueError,ZeroDivisionError): return 0.5
    if delta <= .02: return 1.0
    if delta <= .05: return .8
    if delta <= .10: return .5
    return .1

def score_candidate(track, candidate, release_artists=None):
    source_title = track.get("title") or ""
    target_title = candidate.get("title") or candidate.get("canonical_title") or ""
    source_take, source_alt = take_identity(source_title)
    target_take, target_alt = take_identity(target_title)
    if source_take and target_take and source_take != target_take: return None
    if bool(source_take) != bool(target_take): return None
    if source_alt != target_alt: return None
    if source_alt and not (source_take and target_take and source_take == target_take): return None
    if version_conflict(source_title, target_title): return None
    if bool(LIVE_RE.search(source_title)) != bool(LIVE_RE.search(target_title)): return None
    title_score = title_similarity(source_title, target_title)
    if title_score < .86: return None
    track_names = {normalize(x.get("anv") or x.get("name")) for x in (track.get("artists") or []) if isinstance(x,dict)}
    track_names.discard("")
    candidate_names = {normalize(x) for x in (candidate.get("artist_names") or set())}
    candidate_names.discard("")
    track_level = bool(track_names)
    if not track_names:
        track_names = {normalize(x.get("anv") or x.get("name")) for x in (release_artists or []) if isinstance(x,dict)}
        track_names.discard("")
    if not track_names or not candidate_names: return None
    artist_score = max(
        max(SequenceMatcher(None,left,right).ratio(),
            len(set(left.split()) & set(right.split())) / max(1,len(set(left.split()) | set(right.split()))))
        for left in track_names for right in candidate_names
    )
    if artist_score < .62: return None
    dur_score = duration_score(track.get("duration_ms"), candidate.get("duration_ms"))
    score = .68*title_score + .22*artist_score + .10*dur_score
    if source_take and target_take and source_take == target_take: score = min(1.0,score+.03)
    elif source_take or target_take or source_alt != target_alt: score -= .08
    if not track_level: score -= .06
    return {"recording_id":candidate["id"],"score":max(0.0,min(1.0,score)),
            "title_similarity":title_score,"artist_similarity":artist_score,
            "duration_similarity":dur_score}

def match_recording(track, release_artists, index):
    """Return only a unique high-confidence match; never merge conflicting takes."""
    tokens = set(title_core(track.get("title")).split())
    pool = {}
    for token in tokens:
        for candidate in index.get(token, []): pool[candidate["id"]] = candidate
    for candidate in index.get(normalize(track.get("title")), []): pool[candidate["id"]] = candidate
    ranked = []
    for candidate in pool.values():
        result = score_candidate(track,candidate,release_artists)
        if result: ranked.append(result)
    ranked.sort(key=lambda x:(-x["score"],x["recording_id"]))
    if not ranked or ranked[0]["score"] < .88: return None
    if len(ranked)>1 and ranked[0]["score"]-ranked[1]["score"] < .06: return None
    return ranked[0]["recording_id"]


def match_recording_sqlite(db, track, release_artists=None, candidate_limit=500):
    """Query a disk-backed FTS index; do not materialize the MusicBrainz catalog in RAM."""
    tokens = sorted(set(title_core(track.get("title")).split()))
    if not tokens:
        return None
    queries = []
    if len(tokens) > 1:
        queries.append(" AND ".join('"' + token.replace('"', '""') + '"' for token in tokens))
    queries.append(" OR ".join('"' + token.replace('"', '""') + '"' for token in tokens))
    ranked = []
    seen = set()
    for query in queries:
        try:
            candidates = db.execute(
                """SELECT f.recording_id,r.canonical_title,r.duration_ms,
                          (SELECT GROUP_CONCAT(rac.credited_name, char(31))
                           FROM recording_artist_credit rac WHERE rac.recording_id=r.id) AS artist_names
                   FROM recording_fts f
                   JOIN recording r ON r.id=f.recording_id
                   WHERE recording_fts MATCH ?
                   ORDER BY bm25(recording_fts)
                   LIMIT ?""",
                (query, candidate_limit),
            ).fetchall()
        except Exception as error:
            if "fts5" in str(error).casefold() or "no such table" in str(error).casefold():
                raise RuntimeError("SQLite FTS5 recording index is required for memory-safe full MusicBrainz matching") from error
            raise
        for recording_id,title,duration,credits in candidates:
            if recording_id in seen:
                continue
            seen.add(recording_id)
            candidate={"id":recording_id,"title":title,"duration_ms":duration,
                       "artist_names":set((credits or "").split(chr(31))) - {""}}
            result=score_candidate(track,candidate,release_artists)
            if result:
                ranked.append(result)
        if ranked:
            break
    ranked.sort(key=lambda x:(-x["score"],x["recording_id"]))
    if not ranked or ranked[0]["score"] < .88:
        return None
    if len(ranked)>1 and ranked[0]["score"]-ranked[1]["score"] < .06:
        return None
    return ranked[0]["recording_id"]
