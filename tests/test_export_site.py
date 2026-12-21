"""Tests the database-to-frontend export contract, including release history, credits, and identifiers."""

import sqlite3
import unittest
from pathlib import Path
from scripts.export_site import export_catalog

ROOT = Path(__file__).resolve().parents[1]


class ExportSearchMetadataTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        self.db.execute(
            "INSERT INTO person(id,canonical_name,birth_date,death_date) VALUES(?,?,?,?)",
            ("p-performer", "Miles Davis", "1926-05-26", "1991-09-28"),
        )
        self.db.execute(
            "INSERT INTO person_alias(person_id,alias) VALUES(?,?)",
            ("p-performer", "Miles Dewey Davis"),
        )
        self.db.execute(
            "INSERT INTO person(id,canonical_name,birth_date) VALUES(?,?,?)",
            ("p-composer", "Thelonious Monk", "1917-10-10"),
        )
        self.db.execute(
            "INSERT INTO person(id,canonical_name) VALUES(?,?)",
            ("p-lyricist", "Bernie Hanighen"),
        )
        self.db.execute(
            "INSERT INTO recording(id,canonical_title,duration_ms,review_status) VALUES(?,?,?,?)",
            ("r-1", "'Round Midnight", 340000, "verified"),
        )
        self.db.execute(
            """INSERT INTO recording_credit(id,recording_id,person_id,credit_type,source_status)
               VALUES(?,?,?,?,?)""",
            ("rc-1", "r-1", "p-performer", "performer", "verified"),
        )
        self.db.execute(
            "INSERT INTO musical_work(id,canonical_title) VALUES(?,?)",
            ("w-1", "'Round Midnight"),
        )
        self.db.execute(
            "INSERT INTO recording_work(recording_id,work_id) VALUES(?,?)",
            ("r-1", "w-1"),
        )
        self.db.executemany(
            """INSERT INTO work_credit(id,work_id,person_id,role,source_status)
               VALUES(?,?,?,?,?)""",
            [
                ("wc-1", "w-1", "p-composer", "composer", "verified"),
                ("wc-2", "w-1", "p-lyricist", "lyricist", "candidate"),
            ],
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()



    def test_export_deduplicates_common_bass_and_drum_synonyms(self):
        instruments = [
            ("i-bass", "bass"), ("i-double-bass", "double bass"),
            ("i-drums", "drums"), ("i-drum-set", "drums (drum set)"),
        ]
        self.db.executemany("INSERT INTO instrument(id,name) VALUES(?,?)", instruments)
        self.db.executemany(
            "INSERT INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
            [("rc-1", instrument_id) for instrument_id, _ in instruments],
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["credits"][0]["instruments"], ["double bass", "drums (drum set)"])



    def test_recording_label_falls_back_to_earliest_release_appearance(self):
        self.db.execute(
            """INSERT INTO release(id,title,release_date,release_date_precision,label,catalog_number,format)
               VALUES(?,?,?,?,?,?,?)""",
            ("rel-1","Kind of Blue","1959","year","Columbia","CS 8163","12 inch Vinyl"),
        )
        self.db.execute(
            """INSERT INTO release_track(id,release_id,recording_id,track_number,track_title)
               VALUES(?,?,?,?,?)""",
            ("rt-1","rel-1","r-1",1,"'Round Midnight"),
        )
        recording=export_catalog(self.db)[0]
        self.assertEqual(recording["label"],"Columbia")
        self.assertEqual(recording["releaseAppearances"][0]["label"],"Columbia")

    def test_earliest_release_confidence_uses_matching_accepted_evidence(self):
        self.db.execute("INSERT INTO source(id,name,source_type,url) VALUES(?,?,?,?)",
                        ("s-official","Artist Official Site","official_site","https://example.test/"))
        self.db.execute("UPDATE recording SET earliest_release_date=?,earliest_release_precision=? WHERE id=?",
                        ("1959-08-17","day","r-1"))
        self.db.execute("""INSERT INTO source_assertion
            (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
             source_locator,confidence,assertion_status,notes)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            ("sa-earliest","recording","r-1","earliest_release_date","1959-08-17",
             "s-official","https://example.test/","Original issue date","high","accepted",
             "Official original issue date."))
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["earliestReleaseDate"]["confidence"], "high")


    def test_conflicting_unaccepted_earliest_release_years_export_as_unresolved(self):
        self.db.execute("INSERT INTO source(id,name,source_type,url) VALUES(?,?,?,?)",
                        ("s-mb","MusicBrainz","database","https://musicbrainz.org/"))
        self.db.execute("INSERT INTO source(id,name,source_type,url) VALUES(?,?,?,?)",
                        ("s-archive","Blue Note archive","publication","https://example.test/archive.pdf"))
        self.db.execute("UPDATE recording SET earliest_release_date=?,earliest_release_precision=? WHERE id=?",
                        ("1958","year","r-1"))
        for sid,value,locator in (("s-mb","1958","release-track:1:1"),
                                  ("s-archive","1959-01","Original issue catalogue")):
            self.db.execute("""INSERT INTO source_assertion
                (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                 source_locator,confidence,assertion_status,notes)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                ("sa-"+sid,"recording","r-1","earliest_release_date",value,sid,
                 "https://example.test/",locator,"medium","candidate",
                 "Unresolved original issue date."))
        recording=export_catalog(self.db)[0]
        self.assertIsNone(recording["earliestReleaseDate"]["value"])
        self.assertEqual(recording["earliestReleaseDate"]["precision"],"unknown")
        self.assertEqual(len([e for e in recording["fieldEvidence"] if e["field"]=="earliest_release_date"]),2)


    def test_later_reissues_do_not_make_earliest_release_date_ambiguous(self):
        self.db.execute("INSERT INTO source(id,name,source_type,url) VALUES(?,?,?,?)",
                        ("s-mb","MusicBrainz","database","https://musicbrainz.org/"))
        self.db.execute("UPDATE recording SET earliest_release_date=?,earliest_release_precision=? WHERE id=?",
                        ("1959","year","r-1"))
        for sid,value in (("1959","1959"),("1961","1961"),("1993","1993")):
            self.db.execute("""INSERT INTO source_assertion
                (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                 source_locator,confidence,assertion_status,notes)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                ("sa-"+sid,"recording","r-1","earliest_release_date",value,"s-mb",
                 "https://musicbrainz.org/","release-track:1:1","medium","candidate",
                 "Release appearance date."))
        recording=export_catalog(self.db)[0]
        self.assertEqual(recording["earliestReleaseDate"]["value"],"1959")
        self.assertEqual(recording["earliestReleaseDate"]["precision"],"year")

    def test_group_artist_credit_exports_as_group_not_personnel(self):
        self.db.execute(
            "INSERT INTO musical_group(id,name) VALUES(?,?)",
            ("g-bill-evans-trio", "Bill Evans Trio"),
        )
        self.db.execute(
            """INSERT INTO recording_artist_credit
               (id,recording_id,artist_mbid,credited_name,artist_type,group_id,source_status,display_order)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("rac-1", "r-1", "mbid-trio", "Bill Evans Trio", "group",
             "g-bill-evans-trio", "candidate", 1),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["groupName"], "Bill Evans Trio")
        self.assertEqual(recording["artistCredits"][0]["entityType"], "group")
        self.assertEqual(recording["artistCredits"][0]["name"], "Bill Evans Trio")
        self.assertEqual([credit["name"] for credit in recording["credits"]], ["Miles Davis"])

    def test_export_includes_release_appearances_for_recording(self):
        self.db.execute(
            "INSERT INTO release(id,title,release_date,release_date_precision,label,catalog_number,format,country) VALUES(?,?,?,?,?,?,?,?)",
            ("rel-1", "Blue Train", "1957-09", "month", "Columbia", "CL 1093", "12-inch vinyl", "US"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,disc_number,track_number,track_title,duration_ms) VALUES(?,?,?,?,?,?,?)",
            ("rt-1", "rel-1", "r-1", 1, 3, "'Round Midnight", 340000),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(len(recording["releaseAppearances"]), 1)
        appearance = recording["releaseAppearances"][0]
        self.assertEqual(appearance["title"], "Blue Train")
        self.assertEqual(appearance["date"], "1957-09")
        self.assertEqual(appearance["label"], "Columbia")
        self.assertEqual(appearance["catalogNumber"], "CL 1093")
        self.assertEqual((appearance["discNumber"], appearance["trackNumber"]), (1, 3))



    def test_export_includes_discogs_release_metadata_tags_labels_identifiers_and_evidence(self):
        from scripts.ingest_discogs import SOURCE_ID, stable_id
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            (SOURCE_ID, "Discogs monthly data dump", "database"),
        )
        release_id = stable_id("discogs-release", "901")
        self.db.execute(
            """INSERT INTO release
               (id,title,release_date,release_date_precision,country,label,catalog_number,format,discogs_release_id)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (release_id, "Kind of Blue", "1959-08-17", "day", "US", "Columbia", "CL 1355", "Vinyl, LP, Album", "901"),
        )
        self.db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,position,track_title,duration_ms)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("discogs-track-1", release_id, "r-1", 1, 1, "A1", "So What", 562000),
        )
        self.db.executemany(
            "INSERT INTO release_tag(release_id,tag,tag_type,source_id) VALUES(?,?,?,?)",
            [(release_id, "Jazz", "genre", SOURCE_ID), (release_id, "Modal", "style", SOURCE_ID)],
        )
        self.db.execute(
            "INSERT INTO release_label(id,release_id,discogs_label_id,name,catalog_number,source_id) VALUES(?,?,?,?,?,?)",
            ("label-1", release_id, "5", "Columbia", "CL 1355", SOURCE_ID),
        )
        self.db.execute(
            "INSERT INTO release_identifier(id,release_id,identifier_type,value,description,source_id) VALUES(?,?,?,?,?,?)",
            ("identifier-1", release_id, "Barcode", "0123456789", None, SOURCE_ID),
        )
        self.db.execute(
            """INSERT INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,assertion_status)
               VALUES(?,?,?,?,?,?,?)""",
            ("release-assertion-1", "release", release_id, "label", "Columbia", SOURCE_ID, "candidate"),
        )
        recording = export_catalog(self.db)[0]
        appearance = recording["releaseAppearances"][0]
        self.assertEqual(appearance["title"], "Kind of Blue")
        self.assertEqual(appearance["position"], "A1")
        self.assertEqual(appearance["genres"], ["Jazz"])
        self.assertEqual(appearance["styles"], ["Modal"])
        self.assertEqual(appearance["labels"], [{"name": "Columbia", "catalogNumber": "CL 1355", "discogsLabelId": "5", "source": "Discogs monthly data dump"}])
        self.assertEqual(appearance["identifiers"], [{"type": "Barcode", "value": "0123456789", "description": None, "source": "Discogs monthly data dump"}])
        self.assertEqual(appearance["fieldEvidence"][0]["field"], "label")
        self.assertEqual(appearance["fieldEvidence"][0]["source"], "Discogs monthly data dump")



    def test_export_includes_discogs_release_metadata_and_tags(self):
        from scripts.ingest_discogs import SOURCE_ID, stable_id
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            (SOURCE_ID, "Discogs monthly data dump", "database"),
        )
        release_id = stable_id("discogs-release", "901")
        self.db.execute(
            """INSERT INTO release
               (id,title,release_date,release_date_precision,country,label,catalog_number,format,discogs_release_id)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (release_id, "Kind of Blue", "1959-08-17", "day", "US", "Columbia", "CL 1355", "Vinyl, LP, Album", "901"),
        )
        self.db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,position,track_title,duration_ms)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("discogs-track-1", release_id, "r-1", 1, 1, "A1", "So What", 562000),
        )
        self.db.executemany(
            "INSERT INTO release_tag(release_id,tag,tag_type,source_id) VALUES(?,?,?,?)",
            [(release_id, "Jazz", "genre", SOURCE_ID), (release_id, "Modal", "style", SOURCE_ID)],
        )
        recording = export_catalog(self.db)[0]
        appearance = recording["releaseAppearances"][0]
        self.assertEqual(appearance["title"], "Kind of Blue")
        self.assertEqual(appearance["position"], "A1")
        self.assertEqual(appearance["genres"], ["Jazz"])
        self.assertEqual(appearance["styles"], ["Modal"])

    def test_export_includes_recording_isrc_observations(self):
        from scripts.ingest_musicbrainz import SOURCE_ID
        self.db.execute("INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
                        (SOURCE_ID, "MusicBrainz Core", "database"))
        self.db.execute(
            """INSERT INTO recording_identifier_observation
               (id,recording_id,namespace,external_id,source_id) VALUES(?,?,?,?,?)""",
            ("obs-isrc", "r-1", "isrc", "USAAA1234567", SOURCE_ID),
        )
        recording = export_catalog(self.db)[0]
        self.assertIn({"namespace": "isrc", "value": "USAAA1234567"}, recording["externalIdentifiers"])

    def test_candidate_performer_credit_exports_matching_source_evidence(self):
        from scripts.ingest_discogs import SOURCE_ID
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            (SOURCE_ID, "Discogs Release Dump", "discography"),
        )
        self.db.execute(
            """UPDATE recording_credit SET source_status='candidate',
               credited_as='Miles Davis',role_note='Trumpet' WHERE id='rc-1'"""
        )
        self.db.execute(
            """INSERT INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                source_locator,confidence,assertion_status,notes)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            ("assertion-1","recording","r-1","performer_credit",
             '{"person":"Miles Davis","role":"Trumpet","release_id":"123","track_position":"2"}',
             SOURCE_ID,"https://discogs.com/release/123","Release 123; track 2",
             "medium","candidate","Matched by conservative title, duration, and artist criteria."),
        )
        recording = export_catalog(self.db)[0]
        credit = recording["credits"][0]
        self.assertEqual(credit["sourceStatus"], "candidate")
        self.assertEqual(len(credit["sourceEvidence"]), 1)
        self.assertEqual(credit["sourceEvidence"][0]["locator"], "Release 123; track 2")
        self.assertEqual(credit["sourceEvidence"][0]["source"], "Discogs Release Dump")
        self.assertTrue(any(e["field"] == "performer_credit" and e["source"] == "Discogs Release Dump" for e in recording["fieldEvidence"]))

    def test_candidate_evidence_does_not_cross_attach_between_homonyms(self):
        from scripts.ingest_discogs import SOURCE_ID
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            (SOURCE_ID, "Discogs Release Dump", "discography"),
        )
        self.db.execute("INSERT INTO person(id,canonical_name) VALUES(?,?)", ("p-homonym", "Miles Davis"))
        self.db.executemany(
            """INSERT INTO recording_credit
               (id,recording_id,person_id,credit_type,credited_as,role_note,source_status)
               VALUES(?,?,?,'performer',?,?, 'candidate')""",
            [
                ("rc-miles-1","r-1","p-performer","Miles Davis","Trumpet"),
                ("rc-miles-2","r-1","p-homonym","Miles Davis","Trumpet"),
            ],
        )
        self.db.executemany(
            """INSERT INTO external_identifier
               (id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES(?, 'person', ?, 'discogs-artist', ?, ?)""",
            [
                ("xid-1","p-performer","artist-1",SOURCE_ID),
                ("xid-2","p-homonym","artist-2",SOURCE_ID),
            ],
        )
        for n, person, artist in [(1,"Miles Davis","artist-1"),(2,"Miles Davis","artist-2")]:
            self.db.execute(
                """INSERT INTO source_assertion
                   (id,entity_type,entity_id,field_name,asserted_value,source_id,
                    source_locator,confidence,assertion_status)
                   VALUES(?, 'recording', 'r-1', 'performer_credit', ?, ?, ?, 'medium', 'candidate')""",
                (f"assertion-{n}", __import__("json").dumps({
                    "person": person, "discogs_artist_id": artist, "role": "Trumpet"
                }), SOURCE_ID, f"Release {n}; track A1"),
            )
        recording = export_catalog(self.db)[0]
        evidence = {credit["personId"]: credit["sourceEvidence"] for credit in recording["credits"]}
        self.assertEqual(evidence["p-performer"][0]["locator"], "Release 1; track A1")
        self.assertEqual(evidence["p-homonym"][0]["locator"], "Release 2; track A1")

    def test_export_includes_session_scoped_discography_evidence(self):
        self.db.execute("INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
                        ("brian", "BRIAN-published session discographies", "discography"))
        self.db.execute(
            """INSERT INTO recording_session
               (id,source_id,source_url,source_locator,leader,session_date,
                session_date_precision,location,personnel_raw,notes_raw,confidence)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            ("session-1", "brian", "https://jazzdiscography.com/report", "session-1",
             "Miles Davis", "1958-05-26", "day", "Columbia 30th Street Studio",
             "Miles Davis (t), John Coltrane (ts)", '["Source: original session sheet"]', "medium"),
        )
        self.db.execute(
            """INSERT INTO recording_session_track
               (id,session_id,recording_id,source_track_title,track_position,
                source_duration_ms,match_status,match_rationale,matrix_text,issue_text)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            ("session-track-1", "session-1", "r-1", "'Round Midnight", "a",
             340000, "candidate", "Exact title and credited-musician overlap",
             "tk 06", '["Columbia LP CL 1093"]'),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(len(recording["sessionEvidence"]), 1)
        evidence = recording["sessionEvidence"][0]
        self.assertEqual(evidence["date"], "1958-05-26")
        self.assertEqual(evidence["location"], "Columbia 30th Street Studio")
        self.assertIn("John Coltrane", evidence["personnelRoster"])
        self.assertEqual(evidence["matchStatus"], "candidate")
        self.assertEqual(evidence["matrixText"], "tk 06")
        self.assertEqual(evidence["issueReferences"], ["Columbia LP CL 1093"])
        self.assertEqual(evidence["source"], "BRIAN-published session discographies")
    def test_export_includes_release_scoped_wikipedia_evidence(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("wikipedia", "Wikipedia album articles", "publication"),
        )
        self.db.execute(
            "INSERT INTO release(id,title,release_date) VALUES(?,?,?)",
            ("rel-wiki", "Kind of Blue", "1959-08-17"),
        )
        self.db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,position,track_title)
               VALUES(?,?,?,?,?,?,?)""",
            ("rt-wiki", "rel-wiki", "r-1", 1, 1, "A1", "So What"),
        )
        self.db.execute(
            """INSERT INTO wikipedia_album_evidence
               (id,source_id,page_id,revision_id,revision_timestamp,retrieved_at,
                source_url,page_title,album_title,artist_text,released_text,recorded_text,
                studio_text,genre_text,label_text,producer_text,album_fields_json,
                section_citations_json,release_id,match_status,match_rationale)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("wa-1", "wikipedia", 123, 456, "2026-12-18T12:00:00Z",
             "2026-12-19T12:00:00Z", "https://en.wikipedia.org/wiki/Kind_of_Blue",
             "Kind of Blue", "Kind of Blue", "Miles Davis", "August 17, 1959",
             "March 2 and April 22, 1959", "Columbia 30th Street Studio", "Jazz",
             "Columbia", "Irving Townsend",
             '{"name":"Kind of Blue","artist":"Miles Davis"}',
             '{"Lead":["https://example.org/liner"]}', "rel-wiki", "candidate",
             "Exact title and artist match"),
        )
        self.db.execute(
            """INSERT INTO wikipedia_track_evidence
               (id,album_evidence_id,release_track_id,track_number,tracklist_index,
                tracklist_template,template_index,track_title,length_text,duration_ms,
                writer_text,music_text,section_citations_json,match_status,match_rationale)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("wt-1", "wa-1", "rt-wiki", 1, 1, "track listing", 5, "So What",
             "9:22", 562000, "Miles Davis", "Miles Davis",
             '["https://example.org/tracklist"]', "candidate",
             "Exact title and track number match"),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(len(recording["wikipediaEvidence"]), 1)
        evidence = recording["wikipediaEvidence"][0]
        self.assertEqual(evidence["source"]["revisionId"], 456)
        self.assertEqual(evidence["releaseContext"]["recordedPeriod"], "March 2 and April 22, 1959")
        self.assertEqual(evidence["trackContext"]["releaseTrackDurationMs"], 562000)
        self.assertEqual(evidence["trackContext"]["matchStatus"], "candidate")
        self.assertEqual(evidence["trackContext"]["tracklistTemplate"], "track listing")
        self.assertEqual(evidence["trackContext"]["templateIndex"], 5)
        self.assertEqual(evidence["source"]["license"], "CC BY-SA 4.0")

    def test_release_appearance_exports_release_level_album_artist(self):
        self.db.execute(
            "INSERT INTO release(id,title,release_date,release_date_precision) VALUES(?,?,?,?)",
            ("rel-first", "First Album", "1959", "year"),
        )
        self.db.execute(
            """INSERT INTO release_artist_credit
               (id,release_id,artist_mbid,credited_name,artist_type,person_id,source_status,display_order)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("rac-release", "rel-first", "artist-mbid", "Miles Davis", "person",
             "p-performer", "verified", 1),
        )
        self.db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,position,track_title)
               VALUES(?,?,?,?,?,?,?)""",
            ("rt-first", "rel-first", "r-1", 1, 1, "A1", "'Round Midnight"),
        )
        appearance = export_catalog(self.db)[0]["releaseAppearances"][0]
        self.assertEqual(appearance["title"], "First Album")
        self.assertEqual(appearance["artistCredits"][0]["name"], "Miles Davis")
        self.assertEqual(appearance["artistCredits"][0]["entityType"], "person")
        self.assertEqual(appearance["artistCredits"][0]["sourceStatus"], "verified")

    def test_export_keeps_performance_and_work_credits_separate(self):
        recording = export_catalog(self.db)[0]
        self.assertEqual([credit["name"] for credit in recording["credits"]], ["Miles Davis"])
        self.assertEqual(recording["credits"][0]["aliases"], ["Miles Dewey Davis"])
        self.assertEqual(recording["works"][0]["title"], "'Round Midnight")
        self.assertEqual(
            [(credit["name"], credit["role"]) for credit in recording["works"][0]["credits"]],
            [("Thelonious Monk", "composer"), ("Bernie Hanighen", "lyricist")],
        )


    def test_export_prefers_musicbrainz_spotify_track_relationship(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("musicbrainz-core", "MusicBrainz Core", "database"),
        )
        track_id = "4iV5W9uYEdYUVa79Axb7Rh"
        self.db.execute(
            """INSERT INTO recording_identifier_observation
               (id,recording_id,namespace,external_id,source_id,source_url)
               VALUES(?,?,?,?,?,?)""",
            ("spotify-link-1", "r-1", "spotify-track", track_id,
             "musicbrainz-core", "https://musicbrainz.org/recording/example"),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["spotify"]["status"], "matched")
        self.assertEqual(recording["spotify"]["trackId"], track_id)
        self.assertEqual(
            recording["spotify"]["url"],
            f"https://open.spotify.com/track/{track_id}",
        )

    def test_export_does_not_choose_between_multiple_musicbrainz_spotify_links(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("musicbrainz-core", "MusicBrainz Core", "database"),
        )
        for index, track_id in enumerate((
            "4iV5W9uYEdYUVa79Axb7Rh",
            "6rqhFgbbKAM0q08w2f6l5q",
        )):
            self.db.execute(
                """INSERT INTO recording_identifier_observation
                   (id,recording_id,namespace,external_id,source_id,source_url)
                   VALUES(?,?,?,?,?,?)""",
                (f"spotify-link-{index}", "r-1", "spotify-track", track_id,
                 "musicbrainz-core", "https://musicbrainz.org/recording/example"),
            )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["spotify"]["status"], "needs_review")
        self.assertIsNone(recording["spotify"]["trackId"])

    def test_export_preserves_existing_confirmed_spotify_match(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("musicbrainz-core", "MusicBrainz Core", "database"),
        )
        linked_track_id = "4iV5W9uYEdYUVa79Axb7Rh"
        confirmed_track_id = "6rqhFgbbKAM0q08w2f6l5q"
        self.db.execute(
            """INSERT INTO recording_identifier_observation
               (id,recording_id,namespace,external_id,source_id,source_url)
               VALUES(?,?,?,?,?,?)""",
            ("spotify-link-existing", "r-1", "spotify-track", linked_track_id,
             "musicbrainz-core", "https://musicbrainz.org/recording/example"),
        )
        self.db.execute(
            """INSERT INTO spotify_match
               (recording_id,spotify_track_id,spotify_url,match_status,match_score)
               VALUES(?,?,?,?,?)""",
            ("r-1", confirmed_track_id,
             f"https://open.spotify.com/track/{confirmed_track_id}", "matched", 1.0),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["spotify"]["status"], "matched")
        self.assertEqual(recording["spotify"]["trackId"], confirmed_track_id)

    def test_export_does_not_preserve_title_match_when_musicbrainz_links_are_ambiguous(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("musicbrainz-core", "MusicBrainz Core", "database"),
        )
        for index, track_id in enumerate((
            "4iV5W9uYEdYUVa79Axb7Rh",
            "6rqhFgbbKAM0q08w2f6l5q",
        )):
            self.db.execute(
                """INSERT INTO recording_identifier_observation
                   (id,recording_id,namespace,external_id,source_id,source_url)
                   VALUES(?,?,?,?,?,?)""",
                (f"ambiguous-{index}", "r-1", "spotify-track", track_id,
                 "musicbrainz-core", "https://musicbrainz.org/recording/example"),
            )
        self.db.execute(
            """INSERT INTO spotify_match
               (recording_id,spotify_track_id,spotify_url,match_status,match_score,query_used)
               VALUES(?,?,?,?,?,?)""",
            ("r-1", "4iV5W9uYEdYUVa79Axb7Rh",
             "https://open.spotify.com/track/4iV5W9uYEdYUVa79Axb7Rh",
             "matched", 1.0, 'track:"\'Round Midnight" artist:"Miles Davis"'),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["spotify"]["status"], "needs_review")
        self.assertIsNone(recording["spotify"]["trackId"])

    def test_export_preserves_exact_current_isrc_match_with_multiple_musicbrainz_links(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("musicbrainz-core", "MusicBrainz Core", "database"),
        )
        for index, track_id in enumerate((
            "4iV5W9uYEdYUVa79Axb7Rh",
            "6rqhFgbbKAM0q08w2f6l5q",
        )):
            self.db.execute(
                """INSERT INTO recording_identifier_observation
                   (id,recording_id,namespace,external_id,source_id,source_url)
                   VALUES(?,?,?,?,?,?)""",
                (f"ambiguous-{index}", "r-1", "spotify-track", track_id,
                 "musicbrainz-core", "https://musicbrainz.org/recording/example"),
            )
        self.db.execute(
            """INSERT INTO recording_identifier_observation
               (id,recording_id,namespace,external_id,source_id,source_url)
               VALUES(?,?,?,?,?,?)""",
            ("isrc-current", "r-1", "isrc", "USABC1234567",
             "musicbrainz-core", "https://musicbrainz.org/recording/example"),
        )
        self.db.execute(
            """INSERT INTO spotify_match
               (recording_id,spotify_track_id,spotify_url,match_status,match_score,query_used)
               VALUES(?,?,?,?,?,?)""",
            ("r-1", "6rqhFgbbKAM0q08w2f6l5q",
             "https://open.spotify.com/track/6rqhFgbbKAM0q08w2f6l5q",
             "matched", 1.0, "isrc:USABC1234567"),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["spotify"]["status"], "matched")
        self.assertEqual(recording["spotify"]["trackId"], "6rqhFgbbKAM0q08w2f6l5q")


    def test_export_includes_verified_release_family_and_edition_provenance(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("s-reissue", "Label reissue notes", "publication"),
        )
        self.db.execute(
            "INSERT INTO release(id,title,release_date,release_date_precision,format) VALUES(?,?,?,?,?)",
            ("rel-original", "Blue Train", "1957", "year", "Vinyl"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES(?,?,?,?,?)",
            ("rt-original", "rel-original", "r-1", 1, "Blue Train"),
        )
        self.db.execute(
            "INSERT INTO release(id,title,release_date,release_date_precision,format) VALUES(?,?,?,?,?)",
            ("rel-expanded", "Blue Train (Expanded Edition)", "1998", "year", "CD"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES(?,?,?,?,?)",
            ("rt-expanded", "rel-expanded", "r-1", 1, "Blue Train"),
        )
        self.db.execute(
            "INSERT INTO release_family(id,title,original_release_id,review_status) VALUES(?,?,?,?)",
            ("family-blue-train", "Blue Train", "rel-original", "verified"),
        )
        self.db.executemany(
            """INSERT INTO release_family_member
               (family_id,release_id,edition_type,review_status,source_id,source_url,source_locator)
               VALUES(?,?,?,?,?,?,?)""",
            [
                ("family-blue-train", "rel-original", "original", "verified", "s-reissue", "https://example.test/original", "Original issue tracklist"),
                ("family-blue-train", "rel-expanded", "expanded", "verified", "s-reissue", "https://example.test/expanded", "Expanded CD tracklist"),
            ],
        )
        appearances = export_catalog(self.db)[0]["releaseAppearances"]
        by_release = {item["releaseId"]: item for item in appearances}
        self.assertEqual(by_release["rel-original"]["releaseFamilyId"], "family-blue-train")
        self.assertEqual(by_release["rel-original"]["releaseFamilyOriginalReleaseId"], "rel-original")
        self.assertEqual(by_release["rel-expanded"]["releaseFamilyMemberStatus"], "verified")
        self.assertEqual(by_release["rel-expanded"]["releaseFamilyEditionType"], "expanded")
        self.assertEqual(by_release["rel-expanded"]["releaseFamilySourceLocator"], "Expanded CD tracklist")

    def test_unverified_release_family_membership_is_not_promoted(self):
        self.db.execute(
            "INSERT INTO release(id,title,release_date) VALUES(?,?,?)",
            ("rel-original", "Blue Train", "1957"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES(?,?,?,?,?)",
            ("rt-original", "rel-original", "r-1", 1, "Blue Train"),
        )
        self.db.execute(
            "INSERT INTO release_family(id,title,original_release_id,review_status) VALUES(?,?,?,?)",
            ("family-blue-train", "Blue Train", "rel-original", "candidate"),
        )
        self.db.execute(
            """INSERT INTO release_family_member(family_id,release_id,edition_type,review_status)
               VALUES(?,?,?,?)""",
            ("family-blue-train", "rel-original", "original", "candidate"),
        )
        appearance = export_catalog(self.db)[0]["releaseAppearances"][0]
        self.assertEqual(appearance["releaseFamilyStatus"], "candidate")
        self.assertEqual(appearance["releaseFamilyMemberStatus"], "candidate")


    def test_export_includes_verified_release_family_and_edition_provenance(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("s-reissue", "Label reissue notes", "publication"),
        )
        self.db.execute(
            "INSERT INTO release(id,title,release_date,release_date_precision,format) VALUES(?,?,?,?,?)",
            ("rel-original", "Blue Train", "1957", "year", "Vinyl"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES(?,?,?,?,?)",
            ("rt-original", "rel-original", "r-1", 1, "Blue Train"),
        )
        self.db.execute(
            "INSERT INTO release(id,title,release_date,release_date_precision,format) VALUES(?,?,?,?,?)",
            ("rel-expanded", "Blue Train (Expanded Edition)", "1998", "year", "CD"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES(?,?,?,?,?)",
            ("rt-expanded", "rel-expanded", "r-1", 1, "Blue Train"),
        )
        self.db.execute(
            "INSERT INTO release_family(id,title,original_release_id,review_status) VALUES(?,?,?,?)",
            ("family-blue-train", "Blue Train", "rel-original", "verified"),
        )
        self.db.executemany(
            """INSERT INTO release_family_member
               (family_id,release_id,edition_type,review_status,source_id,source_url,source_locator)
               VALUES(?,?,?,?,?,?,?)""",
            [
                ("family-blue-train", "rel-original", "original", "verified", "s-reissue", "https://example.test/original", "Original issue tracklist"),
                ("family-blue-train", "rel-expanded", "expanded", "verified", "s-reissue", "https://example.test/expanded", "Expanded CD tracklist"),
            ],
        )
        appearances = export_catalog(self.db)[0]["releaseAppearances"]
        by_release = {item["releaseId"]: item for item in appearances}
        self.assertEqual(by_release["rel-original"]["releaseFamilyId"], "family-blue-train")
        self.assertEqual(by_release["rel-original"]["releaseFamilyOriginalReleaseId"], "rel-original")
        self.assertEqual(by_release["rel-expanded"]["releaseFamilyMemberStatus"], "verified")
        self.assertEqual(by_release["rel-expanded"]["releaseFamilyEditionType"], "expanded")
        self.assertEqual(by_release["rel-expanded"]["releaseFamilySourceLocator"], "Expanded CD tracklist")

    def test_unverified_release_family_membership_is_not_promoted(self):
        self.db.execute(
            "INSERT INTO release(id,title,release_date) VALUES(?,?,?)",
            ("rel-original", "Blue Train", "1957"),
        )
        self.db.execute(
            "INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES(?,?,?,?,?)",
            ("rt-original", "rel-original", "r-1", 1, "Blue Train"),
        )
        self.db.execute(
            "INSERT INTO release_family(id,title,original_release_id,review_status) VALUES(?,?,?,?)",
            ("family-blue-train", "Blue Train", "rel-original", "candidate"),
        )
        self.db.execute(
            """INSERT INTO release_family_member(family_id,release_id,edition_type,review_status)
               VALUES(?,?,?,?)""",
            ("family-blue-train", "rel-original", "original", "candidate"),
        )
        appearance = export_catalog(self.db)[0]["releaseAppearances"][0]
        self.assertEqual(appearance["releaseFamilyStatus"], "candidate")
        self.assertEqual(appearance["releaseFamilyMemberStatus"], "candidate")

if __name__ == "__main__":
    unittest.main()
