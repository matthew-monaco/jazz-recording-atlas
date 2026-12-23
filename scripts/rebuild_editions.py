"""Release-family chronology with conservative album/edition filtering."""
from __future__ import annotations
import math
import re
import unicodedata

def norm(value):
    value=unicodedata.normalize("NFKD",str(value or "").casefold())
    value="".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+",value))

def title_parts(title):
    raw=str(title or "").strip()
    raw=re.sub(r"\s*(?:\(|\[)?(?:5\.[01] mix|stereo mix|mono mix|pitch-corrected|remaster(?:ed)?|\d{4} remaster(?:ed)?)(?:\)|\])?\s*$","",raw,flags=re.I)
    patterns=[
        r"\s*(?:\(|\[)?(take\s*#?\s*\d+[a-z]?|alternate take|alt\.? take|false start|studio sequence(?:\s+\d+)?|live(?: version)?|outtake)(?:\)|\])?\s*$",
        r"\s*[,–—-]\s*(piano intro|intro|alternate version)\s*$"
    ]
    for pattern in patterns:
        m=re.search(pattern,raw,flags=re.I)
        if m:
            return norm(raw[:m.start()]),norm(m.group(1))
    return norm(raw),None

def edition_label(release):
    title=(release.get("title") or "").casefold()
    if "remaster" in title: return "remaster"
    if any(x in title for x in ("expanded","legacy edition","bonus")): return "expanded rerelease"
    return "rerelease"

def credit_text(credit):
    if not isinstance(credit,list): return ""
    out=""
    for item in credit:
        if not isinstance(item,dict): continue
        artist=item.get("artist") or {}
        name=item.get("name") or (artist.get("name") if isinstance(artist,dict) else None)
        if name: out+=str(name)+str(item.get("joinphrase") or "")
    return out.strip()

def tracks_in_release(release):
    rows=[]
    global_offset=0
    for disc_no,medium in enumerate(release.get("media",[]) or [],1):
        medium_tracks=medium.get("tracks",[]) or []
        for position,item in enumerate(medium_tracks,1):
            rec=item.get("recording") or {}
            if not isinstance(rec,dict) or not rec.get("id"): continue
            artist=credit_text(rec.get("artist-credit") or item.get("artist-credit"))
            rows.append({"recording_mbid":rec["id"],"title":item.get("title") or rec.get("title") or "",
                "duration_ms":rec.get("length") or item.get("length"),"disc_number":disc_no,
                "track_number":position,"spotify_position":global_offset+position,"artist":artist})
        global_offset+=len(medium_tracks)
    return rows

def browse_release_group(mb,group_id):
    offset=0
    all_releases=[]
    while True:
        payload=mb.get("/release",{
            "release-group":group_id,"limit":100,"offset":offset,
            "inc":"recordings+artist-credits+labels+media+isrcs+recording-level-rels+work-rels+work-level-rels+artist-rels+url-rels"
        })
        batch=payload.get("releases",[]) or []
        if not batch: break
        all_releases.extend(batch)
        offset+=len(batch)
        if offset>=int(payload.get("release-count",offset)): break
    return all_releases

def discover_release_history(mb,group_id,original_release_id,original_tracks,original_release_date,album_title,album_artist,edition_release_ids=None):
    releases=browse_release_group(mb,group_id)
    curated_ids=set(edition_release_ids or [])
    original_ids={x.get("recording_mbid") for x in original_tracks if x.get("recording_mbid")}
    original_keys={title_parts(x.get("title",""))[0] for x in original_tracks}
    original_keys.discard("")
    original_by_key={title_parts(x.get("title",""))[0]:x.get("recording_mbid") for x in original_tracks if x.get("recording_mbid") and not title_parts(x.get("title",""))[1]}
    appearance_map={}
    bonus_map={}
    duplicate_map={}
    qualifying=0
    for release in sorted(releases,key=lambda x:x.get("date") or "9999"):
        if release.get("id")==original_release_id: continue
        date=release.get("date") or ""
        year=date[:4] if len(date)>=4 else None
        if not year or (original_release_date and date and date<=original_release_date): continue
        release_title=norm(release.get("title",""))
        release_artist=norm(credit_text(release.get("artist-credit")))
        if norm(album_title) not in release_title or norm(album_artist) not in release_artist:
            continue
        rows=tracks_in_release(release)
        row_ids={x["recording_mbid"] for x in rows}
        row_keys={title_parts(x["title"])[0] for x in rows}
        coverage_ids=len(original_ids & row_ids)
        coverage_titles=len(original_keys & row_keys)
        required=max(1,math.ceil(len(original_ids)*0.8))
        if max(coverage_ids,coverage_titles)<required:
            continue
        qualifying+=1
        edition=edition_label(release)
        appearance={"release_id":release.get("id"),"title":release.get("title"),"date":date,
                    "year":year,"edition_type":edition}
        for row in rows:
            rid=row["recording_mbid"]
            if rid in original_ids:
                appearance_map.setdefault(rid,[]).append(appearance)
                continue
            if release.get("id") not in curated_ids:
                continue
            key,variant=title_parts(row["title"])
            if not row["artist"] or norm(album_artist) not in norm(row["artist"]):
                continue
            title_l=norm(row["title"])
            if any(x in title_l for x in ("making of","interview","commentary","documentary","the miles davis story","recording session")):
                continue
            if any(x in title_l for x in ("5.0 mix","5.1 mix","stereo mix","mono mix","pitch corrected","remaster")):
                target_id=original_by_key.get(key)
                if target_id:
                    appearance_map.setdefault(target_id,[]).append(appearance)
                else:
                    duplicate_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],"reason":"mix/remaster variant without a matching original composition","release_appearances":[]})["release_appearances"].append(appearance)
                continue
            if key in original_keys and not variant:
                duplicate_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],"reason":"same composition title as original programme; recording identity must be reconciled","release_appearances":[]})["release_appearances"].append(appearance)
                continue
            if key not in original_keys and row["track_number"]<=len(original_tracks) and row["disc_number"]==1:
                continue
            current=bonus_map.get(rid)
            if current is None:
                current={"recording_mbid":rid,"title":row["title"],"duration_ms":row["duration_ms"],
                    "first_appearance_year":year,"first_appearance_label":f"from {year} {edition}",
                    "first_release_id":release.get("id"),"first_release_title":release.get("title"),
                    "release_appearances":[],"artist":row["artist"],
                    "disc_number":row["disc_number"],"track_number":row["track_number"],"spotify_position":row["spotify_position"]}
                bonus_map[rid]=current
            track_appearance={**appearance,"disc_number":row["disc_number"],"track_number":row["track_number"],"spotify_position":row["spotify_position"]}
            current["release_appearances"].append(track_appearance)
            if date and date<(current.get("first_release_date") or "9999"):
                current["first_release_date"]=date
                current["first_appearance_year"]=year
                current["first_appearance_label"]=f"from {year} {edition}"
                current["first_release_id"]=release.get("id")
                current["first_release_title"]=release.get("title")
                current["disc_number"]=row["disc_number"]
                current["track_number"]=row["track_number"]
                current["spotify_position"]=row["spotify_position"]
    return {"release_count":len(releases),"qualifying_release_count":qualifying,
        "curated_edition_ids":sorted(curated_ids),"appearances":appearance_map,
        "bonus_track_candidates":list(bonus_map.values()),"duplicate_candidates":list(duplicate_map.values())}
