"""Durable, resumable checkpoints for album research.

Checkpoint writes are atomic. A checkpoint is reusable only when the album's
identity/configuration fingerprint still matches the queued request.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def album_fingerprint(album: dict[str, Any]) -> str:
    # Lyricist applicability is a publication-review decision applied after
    # recording research. Updating that review must not discard expensive,
    # source-backed recording/session research. Other queue changes still
    # invalidate the checkpoint.
    research_album = {
        key: value for key, value in album.items()
        if key not in {
            "lyricist_status_overrides", "lyricist_status_source_url",
            "composer_replace_overrides", "composer_note_overrides",
            "personnel_replace_overrides", "personnel_instrument_overrides",
            "personnel_overrides", "personnel_recording_overrides", "composer_overrides", "lyricist_overrides",
            "non_composition_overrides", "composer_source_url", "personnel_source_url",
        }
    }
    identity = {"pipeline_revision": "v2.1", "album": research_album}
    payload = json.dumps(identity, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

class ResearchCheckpoint:
    VERSION = 1

    def __init__(self, album: dict[str, Any], root: Path, enabled: bool = True):
        self.album = album
        self.path = root / "data" / "rebuild" / "checkpoints" / f'{album["id"]}.json'
        self.fingerprint = album_fingerprint(album)
        self.enabled = enabled
        self.data: dict[str, Any] = {
            "version": self.VERSION,
            "album_id": album["id"],
            "album_fingerprint": self.fingerprint,
            "status": "in_progress",
            "completed_stages": [],
            "stage": "initializing",
            "report": None,
            "updated_at": None,
        }
        if enabled and self.path.exists():
            try:
                existing = json.loads(self.path.read_text(encoding="utf-8"))
                if (
                    existing.get("version") == self.VERSION
                    and existing.get("album_id") == album["id"]
                    and existing.get("album_fingerprint") == self.fingerprint
                ):
                    self.data = existing
            except (OSError, ValueError, TypeError):
                # A corrupt checkpoint is never trusted as research evidence.
                pass

    def load_report(self) -> dict[str, Any] | None:
        report = self.data.get("report")
        if not isinstance(report, dict):
            return None
        return report

    def is_stage_complete(self, stage: str) -> bool:
        return stage in self.data.get("completed_stages", [])

    def completed_recording_ids(self) -> set[str]:
        report = self.load_report() or {}
        return {
            str(track.get("recording_mbid"))
            for track in report.get("tracks", [])
            if track.get("recording_mbid")
        }

    def save(
        self,
        report: dict[str, Any],
        stage: str,
        people_cache: dict[str, Any] | None = None,
        *,
        stage_complete: bool = False,
        status: str = "in_progress",
    ) -> None:
        if not self.enabled:
            return
        completed = list(self.data.get("completed_stages", []))
        if stage_complete and stage not in completed:
            completed.append(stage)
        elif not stage_complete and stage in completed:
            completed.remove(stage)
        self.data.update({
            "status": status,
            "stage": stage,
            "completed_stages": completed,
            "report": report,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        self._atomic_json(self.path, self.data)
        if people_cache is not None:
            cache_path = self.path.parent.parent / "people.json"
            self._atomic_json(cache_path, {"version": 1, "people": people_cache})

    def mark_complete(self, report: dict[str, Any], people_cache: dict[str, Any]) -> None:
        self.save(report, "research_complete", people_cache, stage_complete=True, status="research_complete")

    @staticmethod
    def _atomic_json(path: Path, value: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
