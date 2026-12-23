"""Conservative recording identity reconciliation for the clean catalog."""
from __future__ import annotations
import re
import unicodedata

def norm(value: str) -> str:
    value=unicodedata.normalize("NFKD",str(value or "").casefold())
    value="".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+",value))

def take_marker(title: str) -> str | None:
    m=re.search(r"(?:take|tk\.?|alternate take|alt\.? take)\s*#?\s*\d*[a-z]?",title or "",re.I)
    return norm(m.group(0)) if m else None

def canonical_variant(value: str | None, title: str = "") -> str | None:
    combined=norm(" ".join(x for x in [value or "",title or ""] if x))
    if not combined:
        return None
    if "live" in combined:
        return "live"
    if "alternate take" in combined:
        return "alternate take"
    if "false start" in combined:
        return "false start"
    sequence=re.search(r"studio sequence(?:\s+\d+)?",combined)
    if sequence:
        return sequence.group(0)
    take=re.search(r"\btake\s+\d+[a-z]?",combined)
    return take.group(0) if take else norm(value or "") or None

def people_signature(rows):
    return sorted((norm(x.get("mbid") or x.get("name","")), tuple(sorted(norm(i) for i in x.get("instruments",[]) if i))) for x in rows or [])

def same_recording(a: dict, b: dict) -> tuple[bool,str]:
    """Only merge strong identity evidence; title+duration alone never suffice."""
    if a.get("recording_mbid") and a.get("recording_mbid")==b.get("recording_mbid"):
        return True,"same MusicBrainz recording MBID"
    isrc_a=set(a.get("isrcs") or [])
    isrc_b=set(b.get("isrcs") or [])
    if isrc_a & isrc_b:
        return True,"shared ISRC"
    if norm(a.get("composition_key") or a.get("title","")) != norm(b.get("composition_key") or b.get("title","")):
        return False,"different normalized composition title"
    variant_a=canonical_variant(a.get("variant"),a.get("title",""))
    variant_b=canonical_variant(b.get("variant"),b.get("title",""))
    if variant_a!=variant_b:
        return False,"arrangement/version qualifiers differ"
    if norm(a.get("artist","")) != norm(b.get("artist","")):
        return False,"artist credits differ"
    if people_signature(a.get("personnel")) != people_signature(b.get("personnel")):
        return False,"performer/instrument sets differ"
    date_a,date_b=a.get("recording_date"),b.get("recording_date")
    if not date_a or not date_b or norm(date_a)=="not found yet" or norm(date_b)=="not found yet" or date_a!=date_b:
        return False,"recording dates do not independently agree"
    da,db=a.get("duration_ms"),b.get("duration_ms")
    if da is None or db is None or abs(int(da)-int(db))>2000:
        return False,"duration difference exceeds two seconds or is unavailable"
    return True,"normalized title, artist, full personnel, recording date, and duration (within two seconds) all agree"
