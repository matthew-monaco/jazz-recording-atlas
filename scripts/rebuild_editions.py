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
    # Preserve a performance qualifier when the same title also carries a mix label:
    # "Flamenco Sketches (alternate take, 5.0 mix)" is a mix of the alternate take.
    bracket=re.search(r"\s*[\(\[]([^()\[\]]*)[\)\]]\s*$",raw)
    mix_pattern=r"(?:5\.[01]\s*mix|stereo\s+mix|mono\s+mix|alternate\s+mix|different\s+mix|pitch[- ]corrected|remaster(?:ed)?|\d{4}\s+remaster(?:ed)?)"
    if bracket and re.search(mix_pattern,bracket.group(1),re.I):
        qualifier=re.sub(r"\s*[,;]?\s*"+mix_pattern+r"\s*[,;]?\s*"," ",bracket.group(1),flags=re.I).strip(" ,;")
        raw=raw[:bracket.start()]+(f" ({qualifier})" if qualifier else "")
    else:
        raw=re.sub(r"\s*(?:\(|\[)?"+mix_pattern+r"(?:\)|\])?\s*$","",raw,flags=re.I)
    patterns=[
        r"\s*(?:\(|\[)?(take\s*#?\s*\d+[a-z]?|alternate take|alternative take|alt\.? take|false start|studio sequence(?:\s+\d+)?|live(?:\s+at\s+[^)\]]+|\s+version)?|outtake)(?:\)|\])?\s*$",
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
            relations=rec.get("relations",[]) or []
            is_live=any("live" in (rel.get("type") or "").casefold() for rel in relations if isinstance(rel,dict))
            rows.append({"recording_mbid":rec["id"],"title":item.get("title") or rec.get("title") or "",
                "duration_ms":rec.get("length") or item.get("length"),"disc_number":disc_no,
                "track_number":position,"spotify_position":global_offset+position,"artist":artist,"is_live":is_live})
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

def is_mix_title(title):
    return bool(re.search(r"(?:5\.[01]\s*mix|stereo\s+mix|mono\s+mix|alternate\s+mix|different\s+mix|pitch[- ]corrected|remaster(?:ed)?)",str(title or ""),re.I))

def earlier_independent_release_appearances(mb,recording_id,album_release_group_id,
                                            original_release_id,edition_date):
    """Find earlier appearances of this exact recording outside the album family."""
    payload=mb.get(f"/recording/{recording_id}",{
        "inc":"releases+artist-credits","limit":100
    })
    earlier=[]
    for release in payload.get("releases",[]) or []:
        release_id=release.get("id")
        date=release.get("date") or ""
        release_group=(release.get("release-group") or {}).get("id")
        if not date or date>=edition_date:
            continue
        if release_id==original_release_id or release_group==album_release_group_id:
            continue
        earlier.append({
            "release_id":release_id,"title":release.get("title"),
            "date":date,"year":date[:4],
            "artist":credit_text(release.get("artist-credit")),
            "release_group_id":release_group,
        })
    return sorted(earlier,key=lambda x:x.get("date") or "9999")

def match_original_programme(rows, original_tracks):
    """Find the original programme as an ordered subsequence of a later edition."""
    matches={}
    cursor=0
    for original in original_tracks:
        original_id=original.get("recording_mbid")
        original_key,original_variant=title_parts(original.get("title",""))
        found=None
        for index in range(cursor,len(rows)):
            row=rows[index]
            row_key,row_variant=title_parts(row.get("title",""))
            same_id=bool(original_id and row.get("recording_mbid")==original_id)
            same_title=bool(original_key and row_key==original_key and not row_variant)
            if same_id or same_title:
                found=index
                break
        if found is None:
            return None
        matches[found]=original_id
        cursor=found+1
    return matches

def discover_release_history(mb,group_id,original_release_id,original_tracks,original_release_date,album_title,album_artist,edition_release_ids=None):
    # A release-group is the album family. Editions are discovered from that family,
    # not restricted to a hand-maintained list of known reissue IDs.
    releases=browse_release_group(mb,group_id)
    curated_ids=set(edition_release_ids or [])
    release_by_id={x.get("id"):x for x in releases if x.get("id")}
    curated_release_fetch_failures=[]
    # Some legitimate editions are linked to the album by an official discography
    # but are absent from the release-group browse result. Fetch the explicitly
    # curated MusicBrainz release IDs directly rather than silently dropping them.
    for release_id in sorted(curated_ids-release_by_id.keys()):
        try:
            release_by_id[release_id]=mb.release(release_id)
        except Exception as exc:
            curated_release_fetch_failures.append({"release_id":release_id,"reason":str(exc)})
    releases=list(release_by_id.values())
    original_ids={x.get("recording_mbid") for x in original_tracks if x.get("recording_mbid")}
    original_keys={title_parts(x.get("title",""))[0] for x in original_tracks}
    original_keys.discard("")
    original_by_key={title_parts(x.get("title",""))[0]:x.get("recording_mbid") for x in original_tracks if x.get("recording_mbid") and not title_parts(x.get("title",""))[1]}
    appearance_map={}
    bonus_map={}
    duplicate_map={}
    excluded_map={}
    prior_release_cache={}
    pending_mix_appearances={}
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
        if not rows:
            continue
        programme_matches=match_original_programme(rows,original_tracks)
        if programme_matches is None:
            continue
        qualifying+=1
        edition=edition_label(release)
        appearance={"release_id":release.get("id"),"title":release.get("title"),"date":date,
                    "year":year,"edition_type":edition}
        matched_indices=set(programme_matches)
        last_original_index=max(matched_indices)
        for index,row in enumerate(rows):
            rid=row["recording_mbid"]
            track_appearance={**appearance,"disc_number":row["disc_number"],
                "track_number":row["track_number"],"spotify_position":row["spotify_position"]}
            canonical_id=programme_matches.get(index)
            if canonical_id:
                appearance_map.setdefault(canonical_id,[]).append(track_appearance)
                continue
            key,variant=title_parts(row["title"])
            if row.get("is_live") and not variant:
                variant="live"
            # A different mix/master is another appearance of the original performance,
            # never a new performance. Prefer exact title-to-original mapping.
            if is_mix_title(row["title"]):
                if variant:
                    pending_mix_appearances.setdefault((key,variant),[]).append(
                        {"recording_mbid":rid,"title":row["title"],"appearance":track_appearance})
                else:
                    target_id=original_by_key.get(key)
                    if target_id:
                        appearance_map.setdefault(target_id,[]).append(track_appearance)
                    else:
                        duplicate_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],
                            "reason":"mix/master variant could not be mapped unambiguously to an original track",
                            "release_appearances":[]})["release_appearances"].append(track_appearance)
                continue
            # Only material after the complete original programme can be an addition.
            if index<=last_original_index:
                continue
            # Unreviewed release editions may document appearances of original MBIDs,
            # but cannot introduce new recordings into this album's programme.
            if release.get("id") not in curated_ids:
                continue
            # Do not import a recording as an album bonus if that exact performance
            # was issued earlier on a different album or compilation.
            if rid not in prior_release_cache:
                try:
                    prior_release_cache[rid]=earlier_independent_release_appearances(
                        mb,rid,group_id,original_release_id,date)
                except Exception as exc:
                    prior_release_cache[rid]=None
                    excluded_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],
                        "reason":"earlier independent-release history could not be checked",
                        "release_appearances":[],"lookup_error":str(exc)})["release_appearances"].append(track_appearance)
            prior=prior_release_cache[rid]
            if prior is None:
                excluded_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],
                    "reason":"earlier independent-release history could not be checked",
                    "release_appearances":[]})["release_appearances"].append(track_appearance)
                continue
            if prior:
                excluded_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],
                    "reason":"same recording was released earlier outside this album's release group",
                    "earlier_independent_releases":prior,"release_appearances":[]})["release_appearances"].append(track_appearance)
                continue
            # Same song title without an explicit take marker may be a new MB recording
            # ID for the same performance; reconcile independently before creating a track.
            if key in original_keys and not variant:
                duplicate_map.setdefault(rid,{"recording_mbid":rid,"title":row["title"],
                    "reason":"same composition title as original programme; reconcile recording identity",
                    "release_appearances":[]})["release_appearances"].append(track_appearance)
                continue
            # Alternate takes, intros, outtakes and genuinely new songs are distinct tracks.
            if not row["artist"] or norm(album_artist) not in norm(row["artist"]):
                continue
            title_l=norm(row["title"])
            if any(x in title_l for x in ("making of","interview","commentary","documentary",
                "the miles davis story","recording session")):
                continue
            current=bonus_map.get(rid)
            if current is None:
                current={"recording_mbid":rid,"title":row["title"],"duration_ms":row["duration_ms"],
                    "first_appearance_year":year,"first_appearance_label":f"from {year} {edition}",
                    "first_release_id":release.get("id"),"first_release_title":release.get("title"),
                    "first_release_date":date,"release_appearances":[],"artist":row["artist"],"variant":variant,
                    "disc_number":row["disc_number"],"track_number":row["track_number"],
                    "spotify_position":row["spotify_position"]}
                bonus_map[rid]=current
            current["release_appearances"].append(track_appearance)
            if "live" in row["title"].casefold() and "live" not in current.get("title","").casefold():
                current["title"]=row["title"]
                current["variant"]=variant or "live"
            if date and date<(current.get("first_release_date") or "9999"):
                current["first_release_date"]=date
                current["first_appearance_year"]=year
                current["first_appearance_label"]=f"from {year} {edition}"
                current["first_release_id"]=release.get("id")
                current["first_release_title"]=release.get("title")
                current["disc_number"]=row["disc_number"]
                current["track_number"]=row["track_number"]
                current["spotify_position"]=row["spotify_position"]
    # Attach mixes of an alternate take to that alternate-take recording, not to
    # the original studio performance. Releases are chronological, but retain these
    # pending links until all candidates have been discovered.
    for (key,variant),mix_rows in pending_mix_appearances.items():
        target=next((track for track in bonus_map.values()
            if title_parts(track.get("title",""))==(key,variant)),None)
        if target:
            target["release_appearances"].extend(x["appearance"] for x in mix_rows)
        else:
            for mix_row in mix_rows:
                duplicate_map.setdefault(mix_row["recording_mbid"],{
                    "recording_mbid":mix_row["recording_mbid"],"title":mix_row["title"],
                    "reason":"mix of an alternate performance could not be mapped to its canonical take",
                    "release_appearances":[]})["release_appearances"].append(mix_row["appearance"])
    for track in bonus_map.values():
        unique={}
        for appearance in track["release_appearances"]:
            key=appearance.get("release_id")
            if key not in unique: unique[key]=appearance
        track["release_appearances"]=sorted(unique.values(),key=lambda x:x.get("date") or "9999")
    for appearances in appearance_map.values():
        unique={}
        for appearance in appearances:
            key=appearance.get("release_id")
            if key not in unique: unique[key]=appearance
        appearances[:]=sorted(unique.values(),key=lambda x:x.get("date") or "9999")
    return {"release_count":len(releases),"qualifying_release_count":qualifying,
        "curated_edition_ids":sorted(curated_ids),"curated_release_fetch_failures":curated_release_fetch_failures,"appearances":appearance_map,
        "bonus_track_candidates":list(bonus_map.values()),"duplicate_candidates":list(duplicate_map.values()),
        "excluded_candidates":list(excluded_map.values())}

