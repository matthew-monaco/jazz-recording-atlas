-- Run with psql against an isolated MusicBrainz PostgreSQL mirror.
-- These exports are deterministic interchange inputs; they do not modify the source DB.
-- Keep the dump TIMESTAMP, SCHEMA_SEQUENCE and REPLICATION_SEQUENCE beside the outputs.

\copy (SELECT r.gid AS release_mbid, r.name AS title, rg.gid AS release_group_mbid, r.date, r.country::text AS country_id, r.status::text AS status_id, r.barcode, COUNT(t.id)::integer AS track_count FROM release r LEFT JOIN release_group rg ON rg.id = r.release_group LEFT JOIN medium m ON m.release = r.id LEFT JOIN track t ON t.medium = m.id GROUP BY r.id, r.gid, r.name, rg.gid, r.date, r.country, r.status, r.barcode ORDER BY r.gid) TO 'musicbrainz-release-export.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

\copy (SELECT rg.gid AS release_group_mbid, rg.name AS title, rg.type::text AS type_id, ac.name AS artist_credit FROM release_group rg LEFT JOIN artist_credit ac ON ac.id = rg.artist_credit ORDER BY rg.gid) TO 'musicbrainz-release-group-export.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

\copy (SELECT r.gid AS release_mbid, rg.gid AS release_group_mbid, m.position AS medium_position, m.format::text AS format_id, m.name AS medium_title, m.track_count AS medium_track_count, t.position AS track_position, t.number AS printed_track_number, t.name AS track_title, t.gid AS track_mbid, rec.gid AS recording_mbid, rec.name AS recording_title, rec.length AS recording_length_ms FROM release r JOIN release_group rg ON rg.id = r.release_group JOIN medium m ON m.release = r.id JOIN track t ON t.medium = m.id LEFT JOIN recording rec ON rec.id = t.recording ORDER BY r.gid, m.position, t.position, t.id) TO 'musicbrainz-release-track-export.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

-- The track export is the independent PostgreSQL crosscheck for JSON release media.
-- Extend exports for work/artist/instrument relationship assertions by joining link,
-- link_type, l_recording_work, l_artist_recording, l_artist_work, and link_attribute
-- tables according to the exact schema sequence loaded. Do not flatten relationship
-- attributes into a guessed personnel string.
