import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.validate_rebuild_album import validate


def sample_report(track):
    return {
        "album":{"title":"Mingus Ah Um","artist":"Charles Mingus"},
        "tracks": [track],
        "release_history": {"bonus_track_candidates": [], "duplicate_candidates": []},
        "original_track_count": 0,
    }


def sample_track(**updates):
    track = {
        "title": "Bird Calls (alternate)",
        "artist": "Charles Mingus",
        "primary_release_title": "Mingus Ah Um",
        "earliest_release_year": "2009",
        "composer": [{"name": "Charles Mingus", "life_dates":"1922-1979"}],
        "duration_ms": 294000,
        "personnel": [],
        "personnel_status": "not_separately_credited",
        "lyricist_status":"instrumental",
        "personnel_note": "No take-specific performer credits were found; no lineup inferred.",
        "variant": "alternate take",
        "spotify_track_id": "A" * 22,
        "recording_mbid": "recording-id",
        "is_bonus": True,
        "from_release_label": "50th Anniversary Edition",
        "first_appearance_year": "2009",
    }
    track.update(updates)
    return track


class ValidateUncreditedAlternatePersonnelTests(unittest.TestCase):
    def test_explicitly_uncredited_alternate_take_still_needs_track_personnel(self):
        errors=validate(sample_report(sample_track()))
        self.assertTrue(any("missing personnel" in error for error in errors))

    def test_documented_non_composition_needs_no_variant_flag(self):
        track=sample_track(
            title="Symphony Sid Announces the Band",
            variant=None,
            composer=[],
            composer_status="not_a_composition",
            composer_note="Spoken announcement, not a musical composition.",
            lyricist_status="no_lyrics",
            personnel=[{"name":"Symphony Sid Torin","life_dates":"1909-1984","instruments":["spoken word"]}],
            personnel_status="credited",
            is_bonus=False,
            from_release_label=None,
            first_appearance_year=None,
        )
        self.assertEqual(validate(sample_report(track)), [])

    def test_spoken_introduction_can_explicitly_have_no_composer(self):
        track=sample_track(
            title="Introduction by André Francis",variant="spoken introduction",
            composer=[],composer_status="not_a_composition",
            composer_note="Spoken introduction, not a musical composition; no composer is assigned.",
            lyricist_status="not_applicable",
            personnel=[{"name":"André Francis","life_dates":"1925-2019","instruments":["spoken introduction"]}],
            personnel_status=None,personnel_note=None,
        )
        self.assertEqual(validate(sample_report(track)),[])

    def test_missing_personnel_without_explicit_status_still_fails(self):
        track = sample_track()
        track.pop("personnel_status")
        errors = validate(sample_report(track))
        self.assertTrue(any("missing personnel" in error for error in errors))

    def test_live_recording_cannot_use_alternate_take_exception(self):
        track = sample_track(variant="live in Seattle")
        errors = validate(sample_report(track))
        self.assertTrue(any("missing personnel" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
