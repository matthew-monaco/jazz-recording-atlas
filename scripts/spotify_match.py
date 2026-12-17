#!/usr/bin/env python3
"""Rate-limited Spotify candidate search. Never auto-confirms ambiguous matches."""
from __future__ import annotations
import argparse, base64, os, sqlite3, time
from datetime import datetime, timezone
from urllib.parse import urlencode
import requests
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API="https://api.spotify.com/v1"
def token(session: requests.Session) -> str:
    cid=os.getenv("SPOTIFY_CLIENT_ID"); secret=os.getenv("SPOTIFY_CLIENT_SECRET")
    if not cid or not secret: raise SystemExit("Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET in the environment.")
    raw=base64.b64encode((cid+":"+secret).encode()).decode()
    response=session.post("https://accounts.spotify.com/api/token",headers={"Authorization":"Basic "+raw},data={"grant_type":"client_credentials"},timeout=30)
    response.raise_for_status()
    return response.json()["access_token"]
def main() -> None:
    p=argparse.ArgumentParser()
    p.add_argument("--db",default=os.path.join(ROOT,"data","atlas.sqlite3"))
    p.add_argument("--limit",type=int,default=100)
    p.add_argument("--pause",type=float,default=0.35)
    p.add_argument("--dry-run",action="store_true")
    args=p.parse_args()
    db=sqlite3.connect(args.db); db.row_factory=sqlite3.Row
    rows=db.execute("""SELECT r.id,r.canonical_title,r.duration_ms,
      GROUP_CONCAT(p.canonical_name,' ') artists
      FROM recording r LEFT JOIN recording_credit c ON c.recording_id=r.id
      LEFT JOIN person p ON p.id=c.person_id AND c.credit_type IN ('leader','performer')
      WHERE r.review_status IN ('verified','needs_review')
      AND NOT EXISTS(SELECT 1 FROM spotify_match s WHERE s.recording_id=r.id AND s.match_status IN ('matched','not_found'))
      GROUP BY r.id ORDER BY r.canonical_title LIMIT ?""",(args.limit,)).fetchall()
    if not rows: print("No eligible unmatched recordings."); return
    session=requests.Session(); bearer=token(session)
    headers={"Authorization":"Bearer "+bearer}
    for row in rows:
        title=row["canonical_title"]; artists=row["artists"] or ""
        q="track:"+title+((" artist:"+artists) if artists else "")
        if args.dry_run:
            print(row["id"],q); continue
        response=session.get(API+"/search",params={"q":q,"type":"track","limit":10},headers=headers,timeout=30)
        if response.status_code==429:
            time.sleep(int(response.headers.get("Retry-After","2")))
            response=session.get(API+"/search",params={"q":q,"type":"track","limit":10},headers=headers,timeout=30)
        response.raise_for_status()
        items=response.json().get("tracks",{}).get("items",[])
        best=None; best_score=0.0
        for item in items:
            candidate_title=item.get("name","").casefold()
            target=title.casefold()
            title_score=1.0 if candidate_title==target else (0.85 if candidate_title in target or target in candidate_title else 0.0)
            artist_names=" ".join(a.get("name","") for a in item.get("artists",[])).casefold()
            artist_score=0.8 if artists and any(n.casefold() in artist_names for n in artists.split()) else (0.35 if not artists else 0.0)
            duration_score=0.5 if not row["duration_ms"] else max(0.0,1-abs(item.get("duration_ms",0)-row["duration_ms"])/15000)
            score=title_score*0.55+artist_score*0.3+duration_score*0.15
            if score>best_score: best,best_score=item,score
        status="not_found" if not best else ("matched" if best_score>=0.9 else "needs_review")
        if best and status=="matched":
            db.execute("""INSERT OR REPLACE INTO spotify_match(recording_id,spotify_track_id,spotify_uri,spotify_url,match_status,match_score,matched_at,query_used)
                          VALUES(?,?,?,?,?,?,?,?)""",(row["id"],best["id"],best["uri"],best["external_urls"]["spotify"],status,best_score,datetime.now(timezone.utc).isoformat(),q))
        elif best:
            db.execute("""INSERT OR REPLACE INTO spotify_match(recording_id,spotify_track_id,spotify_uri,spotify_url,match_status,match_score,matched_at,query_used)
                          VALUES(?,?,?,?,?,?,?,?)""",(row["id"],best["id"],best["uri"],best["external_urls"]["spotify"],status,best_score,datetime.now(timezone.utc).isoformat(),q))
        else:
            db.execute("""INSERT OR REPLACE INTO spotify_match(recording_id,match_status,matched_at,query_used)
                          VALUES(?,?,?,?)""",(row["id"],status,datetime.now(timezone.utc).isoformat(),q))
        db.commit(); print(row["id"],status,round(best_score,3))
        time.sleep(args.pause)
if __name__=="__main__": main()
