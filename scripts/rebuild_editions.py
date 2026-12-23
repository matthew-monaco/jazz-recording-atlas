"""Release-family chronology and bonus-track discovery using MusicBrainz browse."""
from __future__ import annotations

def edition_label(release):
    title=(release.get("title") or "").casefold()
    secondary=(release.get("status") or "").casefold()
    if "remaster" in title: kind="remaster"
    elif any(x in title for x in ("expanded","legacy edition","bonus")): kind="expanded rerelease"
    elif "compilation" in title or "compilation" in secondary: kind="compilation"
    else: kind="rerelease"
    return kind

def tracks_in_release(release):
    rows=[]
    for disc_no,medium in enumerate(release.get("media",[]) or [],1):
        for position,item in enumerate(medium.get("tracks",[]) or [],1):
            rec=item.get("recording") or {}
            if rec.get("id"):
                rows.append({"recording_mbid":rec["id"],"title":item.get("title") or rec.get("title") or "",
                    "duration_ms":rec.get("length") or item.get("length"),
                    "disc_number":disc_no,"track_number":position})
    return rows

def browse_release_group(mb,group_id):
    offset=0
    all_releases=[]
    while True:
        payload=mb.get("/release",{
            "release-group":group_id,"limit":100,"offset":offset,
            "inc":"recordings+artist-credits+labels+media+isrcs+recording-level-rels+work-level-rels"
        })
        batch=payload.get("releases",[]) or []
        if not batch: break
        all_releases.extend(batch)
        offset += len(batch)
        count=int(payload.get("release-count",offset))
        if offset>=count: break
    return all_releases

def discover_release_history(mb,group_id,original_release_id,original_recording_ids,original_release_date):
    releases=browse_release_group(mb,group_id)
    original_ids=set(original_recording_ids)
    appearance_map={}
    bonus_map={}
    for release in sorted(releases,key=lambda x:x.get("date") or "9999"):
        if release.get("id")==original_release_id: continue
        date=release.get("date") or ""
        year=date[:4] if len(date)>=4 else None
        if not year or (original_release_date and date and date<=original_release_date):
            continue
        edition=edition_label(release)
        appearance={"release_id":release.get("id"),"title":release.get("title"),"date":date,
                    "year":year,"edition_type":edition}
        for track in tracks_in_release(release):
            rid=track["recording_mbid"]
            if rid in original_ids:
                appearance_map.setdefault(rid,[]).append(appearance)
            else:
                current=bonus_map.get(rid)
                if current is None:
                    current={"recording_mbid":rid,"title":track["title"],"duration_ms":track["duration_ms"],
                        "first_appearance_year":year,"first_appearance_label":f"from {year} {edition}",
                        "first_release_id":release.get("id"),"release_appearances":[]}
                    bonus_map[rid]=current
                current["release_appearances"].append(appearance)
                if date and date < (current.get("first_release_date") or "9999"):
                    current["first_release_date"]=date
                    current["first_appearance_year"]=year
                    current["first_appearance_label"]=f"from {year} {edition}"
                    current["first_release_id"]=release.get("id")
    return {"release_count":len(releases),"appearances":appearance_map,
            "bonus_track_candidates":list(bonus_map.values())}
