PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS source (
  source_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  source_type TEXT NOT NULL,
  base_url TEXT
);

CREATE TABLE IF NOT EXISTS person (
  person_id TEXT PRIMARY KEY,
  musicbrainz_artist_id TEXT UNIQUE,
  wikidata_id TEXT UNIQUE,
  canonical_name TEXT NOT NULL,
  birth_year INTEGER,
  death_year INTEGER
);

CREATE TABLE IF NOT EXISTS person_alias (
  person_id TEXT NOT NULL REFERENCES person(person_id),
  alias TEXT NOT NULL,
  PRIMARY KEY(person_id, alias)
);

CREATE TABLE IF NOT EXISTS artist_entity (
  artist_entity_id TEXT PRIMARY KEY,
  musicbrainz_artist_id TEXT UNIQUE,
  entity_type TEXT NOT NULL CHECK(entity_type IN ('person','group','other')),
  display_name TEXT NOT NULL,
  person_id TEXT REFERENCES person(person_id)
);

CREATE TABLE IF NOT EXISTS musical_work (
  work_id TEXT PRIMARY KEY,
  musicbrainz_work_id TEXT UNIQUE,
  canonical_title TEXT NOT NULL,
  normalized_title TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS work_credit (
  work_id TEXT NOT NULL REFERENCES musical_work(work_id),
  person_id TEXT REFERENCES person(person_id),
  credited_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('composer','lyricist')),
  display_order INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(work_id, role, display_order)
);

CREATE TABLE IF NOT EXISTS album (
  album_id TEXT PRIMARY KEY,
  musicbrainz_release_group_id TEXT UNIQUE,
  canonical_title TEXT NOT NULL,
  canonical_artist TEXT NOT NULL,
  original_release_id TEXT,
  original_release_year INTEGER
);

CREATE TABLE IF NOT EXISTS release (
  release_id TEXT PRIMARY KEY,
  musicbrainz_release_id TEXT UNIQUE,
  album_id TEXT REFERENCES album(album_id),
  title TEXT NOT NULL,
  release_date TEXT,
  release_year INTEGER,
  edition_type TEXT,
  label TEXT,
  catalog_number TEXT,
  country TEXT,
  format TEXT
);

CREATE TABLE IF NOT EXISTS recording (
  recording_id TEXT PRIMARY KEY,
  musicbrainz_recording_id TEXT UNIQUE,
  canonical_title TEXT NOT NULL,
  normalized_work_title TEXT NOT NULL,
  variant_label TEXT,
  duration_ms INTEGER NOT NULL CHECK(duration_ms > 0),
  recording_date TEXT,
  primary_release_id TEXT REFERENCES release(release_id),
  primary_release_title TEXT NOT NULL,
  earliest_release_year INTEGER NOT NULL,
  spotify_track_id TEXT NOT NULL UNIQUE CHECK(length(spotify_track_id)=22)
);

CREATE TABLE IF NOT EXISTS recording_artist_credit (
  recording_id TEXT NOT NULL REFERENCES recording(recording_id),
  artist_entity_id TEXT REFERENCES artist_entity(artist_entity_id),
  credited_name TEXT NOT NULL,
  entity_type TEXT NOT NULL CHECK(entity_type IN ('person','group','compound','unknown')),
  join_phrase TEXT NOT NULL DEFAULT '',
  display_order INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(recording_id, display_order)
);

CREATE TABLE IF NOT EXISTS recording_work (
  recording_id TEXT NOT NULL REFERENCES recording(recording_id),
  work_id TEXT NOT NULL REFERENCES musical_work(work_id),
  PRIMARY KEY(recording_id, work_id)
);

CREATE TABLE IF NOT EXISTS recording_personnel (
  recording_id TEXT NOT NULL REFERENCES recording(recording_id),
  person_id TEXT NOT NULL REFERENCES person(person_id),
  instrument TEXT NOT NULL,
  display_order INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(recording_id, person_id, instrument)
);

CREATE TABLE IF NOT EXISTS release_track (
  release_track_id TEXT PRIMARY KEY,
  release_id TEXT NOT NULL REFERENCES release(release_id),
  recording_id TEXT NOT NULL REFERENCES recording(recording_id),
  disc_number INTEGER NOT NULL DEFAULT 1,
  track_number INTEGER NOT NULL,
  track_title TEXT NOT NULL,
  duration_ms INTEGER,
  UNIQUE(release_id, disc_number, track_number)
);

CREATE TABLE IF NOT EXISTS release_family_member (
  album_id TEXT NOT NULL REFERENCES album(album_id),
  release_id TEXT NOT NULL REFERENCES release(release_id),
  first_appearance_year INTEGER NOT NULL,
  edition_type TEXT NOT NULL,
  PRIMARY KEY(album_id, release_id)
);

CREATE TABLE IF NOT EXISTS source_assertion (
  assertion_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  field_name TEXT NOT NULL,
  asserted_value TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES source(source_id),
  source_url TEXT NOT NULL,
  source_locator TEXT,
  retrieved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_gap (
  album_id TEXT NOT NULL REFERENCES album(album_id),
  recording_id TEXT,
  field_name TEXT NOT NULL,
  last_source_attempted TEXT,
  reason TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY(album_id, recording_id, field_name)
);

CREATE INDEX IF NOT EXISTS idx_recording_normalized_title ON recording(normalized_work_title);
CREATE INDEX IF NOT EXISTS idx_recording_artist_credit ON recording_artist_credit(credited_name);
CREATE INDEX IF NOT EXISTS idx_work_credit_person ON work_credit(person_id);
CREATE INDEX IF NOT EXISTS idx_personnel_person ON recording_personnel(person_id);
CREATE INDEX IF NOT EXISTS idx_release_year ON release(release_year);
CREATE INDEX IF NOT EXISTS idx_earliest_release_year ON recording(earliest_release_year);
