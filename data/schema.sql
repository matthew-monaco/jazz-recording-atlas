PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS source (id TEXT PRIMARY KEY,name TEXT NOT NULL,source_type TEXT NOT NULL CHECK(source_type IN('database','discography','publication','label_catalog','official_site','other')),url TEXT,license_name TEXT,terms_url TEXT,attribution_text TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS person (id TEXT PRIMARY KEY,canonical_name TEXT NOT NULL,sort_name TEXT,birth_date TEXT,birth_precision TEXT NOT NULL DEFAULT 'unknown' CHECK(birth_precision IN('year','month','day','unknown')),death_date TEXT,death_precision TEXT NOT NULL DEFAULT 'unknown' CHECK(death_precision IN('year','month','day','unknown')),biography TEXT,wikidata_id TEXT,musicbrainz_id TEXT,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS person_alias (person_id TEXT NOT NULL REFERENCES person(id) ON DELETE CASCADE,alias TEXT NOT NULL,source_id TEXT REFERENCES source(id),PRIMARY KEY(person_id,alias));
CREATE TABLE IF NOT EXISTS musical_group (id TEXT PRIMARY KEY,name TEXT NOT NULL,start_date TEXT,end_date TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS instrument (id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE,family TEXT);
CREATE TABLE IF NOT EXISTS musical_work (id TEXT PRIMARY KEY,canonical_title TEXT NOT NULL,subtitle TEXT,work_type TEXT NOT NULL DEFAULT 'composition',musicbrainz_id TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS work_credit (id TEXT PRIMARY KEY,work_id TEXT NOT NULL REFERENCES musical_work(id) ON DELETE CASCADE,person_id TEXT NOT NULL REFERENCES person(id),role TEXT NOT NULL CHECK(role IN('composer','lyricist','librettist','arranger','translator','other')),source_status TEXT NOT NULL DEFAULT 'candidate' CHECK(source_status IN('verified','candidate','disputed')),UNIQUE(work_id,person_id,role));
CREATE TABLE IF NOT EXISTS group_membership (
 id TEXT PRIMARY KEY,
 group_id TEXT NOT NULL REFERENCES musical_group(id) ON DELETE CASCADE,
 person_id TEXT NOT NULL REFERENCES person(id),
 instrument_id TEXT REFERENCES instrument(id),
 role_note TEXT,
 valid_from TEXT,
 valid_to TEXT,
 source_id TEXT REFERENCES source(id),
 source_status TEXT NOT NULL DEFAULT 'candidate' CHECK(source_status IN('verified','candidate','disputed')),
 notes TEXT,
 UNIQUE(group_id,person_id,valid_from,valid_to)
);
CREATE TABLE IF NOT EXISTS recording (id TEXT PRIMARY KEY,canonical_title TEXT NOT NULL,duration_ms INTEGER CHECK(duration_ms IS NULL OR duration_ms>0),recording_date TEXT,recording_date_precision TEXT NOT NULL DEFAULT 'unknown' CHECK(recording_date_precision IN('year','month','day','unknown')),recording_date_confidence TEXT NOT NULL DEFAULT 'unknown' CHECK(recording_date_confidence IN('high','medium','low','unknown')),earliest_release_date TEXT,earliest_release_precision TEXT NOT NULL DEFAULT 'unknown' CHECK(earliest_release_precision IN('year','month','day','unknown')),group_id TEXT REFERENCES musical_group(id),label TEXT,review_status TEXT NOT NULL DEFAULT 'candidate' CHECK(review_status IN('verified','needs_review','candidate')),merge_cluster_id TEXT,notes TEXT,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS recording_work (recording_id TEXT NOT NULL REFERENCES recording(id) ON DELETE CASCADE,work_id TEXT NOT NULL REFERENCES musical_work(id),work_order INTEGER NOT NULL DEFAULT 1,relationship TEXT NOT NULL DEFAULT 'performance',PRIMARY KEY(recording_id,work_id,work_order));
CREATE TABLE IF NOT EXISTS recording_credit (id TEXT PRIMARY KEY,recording_id TEXT NOT NULL REFERENCES recording(id) ON DELETE CASCADE,person_id TEXT NOT NULL REFERENCES person(id),credit_type TEXT NOT NULL CHECK(credit_type IN('leader','performer','composer','arranger','conductor','producer','engineer','other')),credited_as TEXT,role_note TEXT,source_status TEXT NOT NULL DEFAULT 'candidate' CHECK(source_status IN('verified','candidate','disputed')),display_order INTEGER NOT NULL DEFAULT 100,UNIQUE(recording_id,person_id,credit_type,credited_as));
CREATE TABLE IF NOT EXISTS recording_artist_credit (
 id TEXT PRIMARY KEY, recording_id TEXT NOT NULL REFERENCES recording(id) ON DELETE CASCADE,
 artist_mbid TEXT NOT NULL, credited_name TEXT NOT NULL,
 artist_type TEXT NOT NULL CHECK(artist_type IN('person','group','unknown')),
 person_id TEXT REFERENCES person(id), group_id TEXT REFERENCES musical_group(id),
 source_status TEXT NOT NULL DEFAULT 'candidate' CHECK(source_status IN('verified','candidate','disputed')),
 display_order INTEGER NOT NULL DEFAULT 100,
 CHECK((artist_type='person' AND person_id IS NOT NULL AND group_id IS NULL)
 OR (artist_type='group' AND group_id IS NOT NULL AND person_id IS NULL)
 OR (artist_type='unknown' AND person_id IS NULL AND group_id IS NULL)),
 UNIQUE(recording_id,artist_mbid,display_order)
);
CREATE TABLE IF NOT EXISTS recording_credit_instrument (credit_id TEXT NOT NULL REFERENCES recording_credit(id) ON DELETE CASCADE,instrument_id TEXT NOT NULL REFERENCES instrument(id),PRIMARY KEY(credit_id,instrument_id));
CREATE TABLE IF NOT EXISTS genre (id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE,parent_id TEXT REFERENCES genre(id));
CREATE TABLE IF NOT EXISTS recording_genre (recording_id TEXT NOT NULL REFERENCES recording(id) ON DELETE CASCADE,genre_id TEXT NOT NULL REFERENCES genre(id),PRIMARY KEY(recording_id,genre_id));
CREATE TABLE IF NOT EXISTS release (id TEXT PRIMARY KEY,title TEXT NOT NULL,release_date TEXT,release_date_precision TEXT NOT NULL DEFAULT 'unknown' CHECK(release_date_precision IN('year','month','day','unknown')),country TEXT,label TEXT,catalog_number TEXT,format TEXT,musicbrainz_release_id TEXT,discogs_release_id TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS release_artist_credit (
 id TEXT PRIMARY KEY, release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
 artist_mbid TEXT NOT NULL, credited_name TEXT NOT NULL,
 artist_type TEXT NOT NULL CHECK(artist_type IN('person','group','unknown')),
 person_id TEXT REFERENCES person(id), group_id TEXT REFERENCES musical_group(id),
 source_status TEXT NOT NULL DEFAULT 'candidate' CHECK(source_status IN('verified','candidate','disputed')),
 display_order INTEGER NOT NULL DEFAULT 100,
 CHECK((artist_type='person' AND person_id IS NOT NULL AND group_id IS NULL)
 OR (artist_type='group' AND group_id IS NOT NULL AND person_id IS NULL)
 OR (artist_type='unknown' AND person_id IS NULL AND group_id IS NULL)),
 UNIQUE(release_id,artist_mbid,display_order)
);
CREATE TABLE IF NOT EXISTS release_source_artist_credit (
 id TEXT PRIMARY KEY,
 release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
 source_id TEXT NOT NULL REFERENCES source(id),
 source_artist_id TEXT,
 credited_name TEXT NOT NULL,
 join_text TEXT,
 display_order INTEGER NOT NULL DEFAULT 100,
 UNIQUE(release_id,source_id,source_artist_id,display_order)
);
CREATE TABLE IF NOT EXISTS release_track (id TEXT PRIMARY KEY,release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,recording_id TEXT REFERENCES recording(id),disc_number INTEGER NOT NULL DEFAULT 1,track_number INTEGER NOT NULL,position TEXT,track_title TEXT NOT NULL,duration_ms INTEGER,UNIQUE(release_id,disc_number,track_number));
CREATE TABLE IF NOT EXISTS release_track_artist_credit (
 id TEXT PRIMARY KEY,
 release_track_id TEXT NOT NULL REFERENCES release_track(id) ON DELETE CASCADE,
 discogs_artist_id TEXT,
 credited_name TEXT NOT NULL,
 join_text TEXT,
 source_id TEXT REFERENCES source(id),
 display_order INTEGER NOT NULL DEFAULT 100,
 UNIQUE(release_track_id,discogs_artist_id,display_order)
);
CREATE TABLE IF NOT EXISTS release_tag (release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,tag TEXT NOT NULL,tag_type TEXT NOT NULL CHECK(tag_type IN ('genre','style')),source_id TEXT REFERENCES source(id),PRIMARY KEY(release_id,tag,tag_type));
CREATE TABLE IF NOT EXISTS release_label (
 id TEXT PRIMARY KEY,
 release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
 discogs_label_id TEXT,
 name TEXT NOT NULL,
 catalog_number TEXT,
 source_id TEXT REFERENCES source(id),
 UNIQUE(release_id,discogs_label_id,name,catalog_number)
);
CREATE TABLE IF NOT EXISTS release_identifier (
 id TEXT PRIMARY KEY,
 release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
 identifier_type TEXT NOT NULL,
 value TEXT NOT NULL,
 description TEXT,
 source_id TEXT REFERENCES source(id),
 UNIQUE(release_id,identifier_type,value,description)
);
CREATE TABLE IF NOT EXISTS external_identifier (id TEXT PRIMARY KEY,entity_type TEXT NOT NULL CHECK(entity_type IN('person','work','recording','release','group')),entity_id TEXT NOT NULL,namespace TEXT NOT NULL,external_id TEXT NOT NULL,source_id TEXT REFERENCES source(id),UNIQUE(namespace,external_id));
CREATE TABLE IF NOT EXISTS release_source_identifier (
 id TEXT PRIMARY KEY,
 release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
 source_id TEXT NOT NULL REFERENCES source(id),
 namespace TEXT NOT NULL,
 external_id TEXT NOT NULL,
 source_url TEXT,
 source_locator TEXT,
 UNIQUE(release_id,source_id,namespace,external_id)
);
CREATE INDEX IF NOT EXISTS idx_release_source_identifier_lookup
 ON release_source_identifier(namespace,external_id);
CREATE TABLE IF NOT EXISTS discogs_master_source_record (
 id TEXT PRIMARY KEY,
 master_id TEXT NOT NULL,
 main_release_discogs_id TEXT,
 title TEXT NOT NULL,
 year TEXT,
 artists_json TEXT NOT NULL DEFAULT '[]',
 genres_json TEXT NOT NULL DEFAULT '[]',
 styles_json TEXT NOT NULL DEFAULT '[]',
 source_id TEXT NOT NULL REFERENCES source(id),
 source_url TEXT,
 source_locator TEXT NOT NULL,
 UNIQUE(master_id,source_id,source_locator)
);
CREATE INDEX IF NOT EXISTS idx_discogs_master_source_record_master
 ON discogs_master_source_record(master_id);

CREATE TABLE IF NOT EXISTS source_assertion (id TEXT PRIMARY KEY,entity_type TEXT NOT NULL,entity_id TEXT NOT NULL,field_name TEXT NOT NULL,asserted_value TEXT NOT NULL,source_id TEXT NOT NULL REFERENCES source(id),source_url TEXT,source_locator TEXT,confidence TEXT NOT NULL DEFAULT 'medium' CHECK(confidence IN('high','medium','low','unknown')),assertion_status TEXT NOT NULL DEFAULT 'candidate' CHECK(assertion_status IN('accepted','candidate','rejected','disputed')),observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,notes TEXT);
CREATE TABLE IF NOT EXISTS merge_decision (id TEXT PRIMARY KEY,entity_type TEXT NOT NULL,survivor_id TEXT NOT NULL,merged_id TEXT NOT NULL,decision TEXT NOT NULL CHECK(decision IN('merged','reversed')),rationale TEXT,decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,UNIQUE(entity_type,survivor_id,merged_id,decision));
CREATE TABLE IF NOT EXISTS spotify_match (recording_id TEXT PRIMARY KEY REFERENCES recording(id) ON DELETE CASCADE,spotify_track_id TEXT,spotify_uri TEXT,spotify_url TEXT,match_status TEXT NOT NULL DEFAULT 'pending' CHECK(match_status IN('matched','not_found','pending','needs_review')),match_score REAL,matched_at TEXT,query_used TEXT,notes TEXT);
CREATE INDEX IF NOT EXISTS idx_recording_title ON recording(canonical_title);
CREATE INDEX IF NOT EXISTS idx_recording_dates ON recording(recording_date,earliest_release_date);
CREATE INDEX IF NOT EXISTS idx_credit_person ON recording_credit(person_id);
CREATE INDEX IF NOT EXISTS idx_release_date ON release(release_date);
CREATE INDEX IF NOT EXISTS idx_assertion_entity ON source_assertion(entity_type,entity_id,field_name);
CREATE INDEX IF NOT EXISTS idx_release_track_recording ON release_track(recording_id);

CREATE INDEX IF NOT EXISTS idx_recording_artist_credit ON recording_artist_credit(recording_id,display_order);
CREATE INDEX IF NOT EXISTS idx_release_artist_credit ON release_artist_credit(release_id,display_order);

CREATE INDEX IF NOT EXISTS idx_group_membership_group ON group_membership(group_id,valid_from,valid_to);

CREATE TABLE IF NOT EXISTS recording_identifier_observation (
 id TEXT PRIMARY KEY,
 recording_id TEXT NOT NULL REFERENCES recording(id) ON DELETE CASCADE,
 namespace TEXT NOT NULL,
 external_id TEXT NOT NULL,
 source_id TEXT NOT NULL REFERENCES source(id),
 source_url TEXT,
 UNIQUE(recording_id,namespace,external_id)
);
CREATE INDEX IF NOT EXISTS idx_recording_identifier_value
 ON recording_identifier_observation(namespace,external_id);


-- Session-level evidence from specialist discographies. Personnel remains session-scoped
-- unless a source explicitly documents performance-specific participation.
CREATE TABLE IF NOT EXISTS recording_session (
 id TEXT PRIMARY KEY,
 source_id TEXT NOT NULL REFERENCES source(id),
 source_url TEXT NOT NULL,
 source_locator TEXT NOT NULL,
 leader TEXT,
 session_date TEXT,
 session_date_precision TEXT NOT NULL DEFAULT 'unknown'
   CHECK(session_date_precision IN('day','month','year','unknown')),
 location TEXT,
 venue TEXT,
 label TEXT,
 personnel_raw TEXT,
 notes_raw TEXT,
 report_metadata TEXT,
 confidence TEXT NOT NULL DEFAULT 'low'
   CHECK(confidence IN('high','medium','low','unknown')),
 review_status TEXT NOT NULL DEFAULT 'candidate'
   CHECK(review_status IN('verified','candidate','disputed')),
 observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(source_id,source_url,source_locator)
);

CREATE TABLE IF NOT EXISTS recording_session_track (
 id TEXT PRIMARY KEY,
 session_id TEXT NOT NULL REFERENCES recording_session(id) ON DELETE CASCADE,
 recording_id TEXT REFERENCES recording(id),
 source_track_title TEXT NOT NULL,
 track_position TEXT,
 matrix_text TEXT,
 issue_text TEXT,
 source_locator TEXT,
 source_duration_ms INTEGER CHECK(source_duration_ms IS NULL OR source_duration_ms > 0),
 composer_text TEXT,
 performance_notes TEXT,
 match_status TEXT NOT NULL DEFAULT 'unmatched'
   CHECK(match_status IN('unmatched','needs_review','candidate','verified')),
 match_rationale TEXT,
 UNIQUE(session_id,source_track_title,track_position)
);
CREATE INDEX IF NOT EXISTS idx_session_date ON recording_session(session_date);
CREATE INDEX IF NOT EXISTS idx_session_track_recording ON recording_session_track(recording_id);

-- Wikipedia album-page research is stored as candidate release/release-track evidence.
-- Album-wide fields are never copied to individual recording/session rows.
CREATE TABLE IF NOT EXISTS wikipedia_album_evidence (
 id TEXT PRIMARY KEY,
 source_id TEXT NOT NULL REFERENCES source(id),
 page_id INTEGER NOT NULL,
 revision_id INTEGER NOT NULL,
 revision_timestamp TEXT,
 retrieved_at TEXT NOT NULL,
 source_url TEXT NOT NULL,
 page_title TEXT NOT NULL,
 album_title TEXT,
 artist_text TEXT,
 released_text TEXT,
 recorded_text TEXT,
 studio_text TEXT,
 venue_text TEXT,
 genre_text TEXT,
 label_text TEXT,
 producer_text TEXT,
 album_fields_json TEXT NOT NULL,
 section_citations_json TEXT NOT NULL,
 release_id TEXT REFERENCES release(id),
 match_status TEXT NOT NULL DEFAULT 'unmatched'
   CHECK(match_status IN('unmatched','needs_review','candidate')),
 match_rationale TEXT,
 UNIQUE(page_id,revision_id)
);
CREATE INDEX IF NOT EXISTS idx_wikipedia_album_release ON wikipedia_album_evidence(release_id);

CREATE TABLE IF NOT EXISTS wikipedia_track_evidence (
 id TEXT PRIMARY KEY,
 album_evidence_id TEXT NOT NULL REFERENCES wikipedia_album_evidence(id) ON DELETE CASCADE,
 release_track_id TEXT REFERENCES release_track(id),
 track_number INTEGER,
 tracklist_index INTEGER NOT NULL DEFAULT 1,
 tracklist_template TEXT,
 template_index INTEGER,
 track_title TEXT NOT NULL,
 length_text TEXT,
 duration_ms INTEGER CHECK(duration_ms IS NULL OR duration_ms > 0),
 writer_text TEXT,
 lyrics_text TEXT,
 music_text TEXT,
 arranger_text TEXT,
 extra_text TEXT,
 note_text TEXT,
 section_citations_json TEXT NOT NULL,
 match_status TEXT NOT NULL DEFAULT 'unmatched'
   CHECK(match_status IN('unmatched','needs_review','candidate','ambiguous')),
 match_rationale TEXT,
 UNIQUE(album_evidence_id,tracklist_index,track_number,track_title)
);
CREATE INDEX IF NOT EXISTS idx_wikipedia_track_release_track ON wikipedia_track_evidence(release_track_id);


-- Structured session-scoped personnel. These are not recording credits unless
-- a separate source explicitly ties the musician to a particular performance.
CREATE TABLE IF NOT EXISTS recording_session_personnel (
 id TEXT PRIMARY KEY,
 session_id TEXT NOT NULL REFERENCES recording_session(id) ON DELETE CASCADE,
 person_id TEXT REFERENCES person(id),
 person_name TEXT NOT NULL,
 instrument TEXT NOT NULL,
 applicability_text TEXT,
 source_status TEXT NOT NULL DEFAULT 'candidate'
   CHECK(source_status IN('verified','candidate','disputed')),
 display_order INTEGER NOT NULL DEFAULT 100,
 UNIQUE(session_id,person_name,instrument)
);
CREATE INDEX IF NOT EXISTS idx_session_personnel_session
 ON recording_session_personnel(session_id,display_order);


-- A release family groups one original programme with documented later editions.
-- Membership is explicit and evidence-backed; matching titles alone never establish a family.
CREATE TABLE IF NOT EXISTS release_family (
 id TEXT PRIMARY KEY,
 title TEXT NOT NULL,
 original_release_id TEXT NOT NULL REFERENCES release(id),
 review_status TEXT NOT NULL DEFAULT 'candidate'
   CHECK(review_status IN('verified','candidate','disputed')),
 original_tracklist_status TEXT NOT NULL DEFAULT 'candidate'
   CHECK(original_tracklist_status IN('verified','candidate','incomplete','disputed')),
 notes TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS release_family_member (
 family_id TEXT NOT NULL REFERENCES release_family(id) ON DELETE CASCADE,
 release_id TEXT NOT NULL REFERENCES release(id) ON DELETE CASCADE,
 edition_type TEXT NOT NULL DEFAULT 'reissue'
   CHECK(edition_type IN('original','reissue','remaster','expanded','anniversary','compilation','other')),
 review_status TEXT NOT NULL DEFAULT 'candidate'
   CHECK(review_status IN('verified','candidate','disputed')),
 tracklist_status TEXT NOT NULL DEFAULT 'candidate'
   CHECK(tracklist_status IN('verified','candidate','incomplete','disputed')),
 source_id TEXT REFERENCES source(id),
 source_url TEXT,
 source_locator TEXT,
 notes TEXT,
 PRIMARY KEY(family_id,release_id)
);
CREATE INDEX IF NOT EXISTS idx_release_family_original ON release_family(original_release_id);
CREATE INDEX IF NOT EXISTS idx_release_family_member_release ON release_family_member(release_id,review_status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_release_family_member_unique_release ON release_family_member(release_id);
