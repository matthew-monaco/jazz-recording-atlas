import { useMemo, useState } from "react";
import catalogJson from "./atlas-catalog.json";
import "./atlas.css";

type Person = { name: string; lifeDates?: string | null; instruments?: unknown };
type Appearance = { title: string; date?: string; year: string; format?: string | null };
type Recording = {
  id: string; title: string; compositionKey: string; variantLabel?: string | null;
  artist: string; artistNames: string[]; primaryReleaseTitle: string; earliestReleaseYear: string;
  composer: Person[] | string; composerStatus?: string | null; composerNote?: string | null; lyricist: Person[] | string; durationMs: number;
  personnel: Person[] | string; personnelStatus?: string | null; personnelNote?: string | null; recordingDate: string; spotifyTrackId: string;
  releaseAppearances: Appearance[]; producer?: unknown; label?: unknown; isrcs?: string[];
  sources?: { field?: string; source?: string; url?: string; locator?: string }[];
};
type RecordingFlag = "incomplete" | "false_start" | "spoken_intro" | "spoken_only";
type AlbumTrack = { recordingId: string; position: number; isBonus: boolean; fromReleaseLabel?: string | null; flags?: RecordingFlag[] };
type Album = {
  id: string; title: string; artist: string; originalReleaseDate: string; originalReleaseYear: string;
  originalTrackCount: number; tracklist: AlbumTrack[]; sourceUrl?: string | null; displayNote?: string | null;
};
type Catalog = { albums: Album[]; recordings: Recording[] };
type Filter = { kind: "song" | "artist" | "person" | "composer" | "lyricist" | "instrument" | "primaryAlbum" | "releaseYear" | "duration" | "recordingDate" | "appearance" | "producer" | "label"; value: string };

const catalog = catalogJson as Catalog;
const recordingsById = new Map(catalog.recordings.map((recording) => [recording.id, recording]));

function peopleList(value: Person[] | string | undefined): Person[] {
  if (Array.isArray(value)) return value;
  if (typeof value === "string" && value.trim() && value.toLocaleLowerCase() !== "not found yet") return [{ name: value }];
  return [];
}
function instrumentNames(value: unknown): string[] {
  const fields = [
    "name", "label", "title", "display_name", "displayName",
    "instrument", "instrument_name", "instrumentName", "value", "text",
    "term", "entity", "type",
  ];
  const extract = (item: unknown, depth = 0, seen = new Set<object>()): string[] => {
    if (depth > 8 || item == null) return [];
    if (typeof item === "string") {
      const name = item.trim();
      return name && name !== "[object Object]" ? [name] : [];
    }
    if (Array.isArray(item)) return item.flatMap((entry) => extract(entry, depth + 1, seen));
    if (typeof item !== "object" || seen.has(item)) return [];
    seen.add(item);
    const candidate = item as Record<string, unknown>;
    // Relationship APIs variously return a string, an entity, or a nested
    // relationship wrapper. Resolve known display fields only; never coerce
    // an arbitrary object to text (which produces "[object Object]").
    return fields.flatMap((key) => extract(candidate[key], depth + 1, seen));
  };
  return [...new Set(extract(value).map((name) => name.trim()).filter(Boolean))];
}
function flagLabel(flag: RecordingFlag): string {
  return flag === "false_start" ? "False start" : flag === "spoken_intro" ? "Spoken-only introduction" : flag === "spoken_only" ? "Spoken-only material" : "Incomplete";
}
function artistList(recording: Recording): string[] {
  return recording.artistNames && recording.artistNames.length ? recording.artistNames : recording.artist ? [recording.artist] : [];
}
function formatPerson(person: Person, includeInstruments = false): string {
  const dates = person.lifeDates ? " (" + person.lifeDates + ")" : "";
  const instruments = includeInstruments && instrumentNames(person.instruments).length ? ", " + instrumentNames(person.instruments).join(", ") : "";
  return person.name + dates + instruments;
}
function formatDuration(durationMs: number): string {
  if (!durationMs || durationMs <= 0) return "not found yet";
  const seconds = Math.round(durationMs / 1000);
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}
function matchesSearch(recording: Recording, album: Album, query: string): boolean {
  if (!query) return true;
  const q = query.toLocaleLowerCase();
  const values = [
    recording.title, recording.compositionKey, recording.artist, recording.primaryReleaseTitle,
    recording.earliestReleaseYear, recording.recordingDate, album.title,
    ...artistList(recording),
    ...peopleList(recording.composer).map((person) => formatPerson(person)),
    ...peopleList(recording.lyricist).map((person) => formatPerson(person)),
    ...peopleList(recording.personnel).map((person) => formatPerson(person, true)),
  ];
  return values.some((value) => value.toLocaleLowerCase().includes(q));
}
function matchesFilter(recording: Recording, filter: Filter | null): boolean {
  if (!filter) return true;
  const value = filter.value.toLocaleLowerCase();
  switch (filter.kind) {
    case "song": return (recording.compositionKey || recording.title).toLocaleLowerCase() === value;
    case "artist": return recording.artist.toLocaleLowerCase() === value;
    case "primaryAlbum": return recording.primaryReleaseTitle.toLocaleLowerCase() === value;
    case "releaseYear": return recording.earliestReleaseYear.toLocaleLowerCase() === value;
    case "duration": return String(recording.durationMs) === value;
    case "recordingDate": return recording.recordingDate.toLocaleLowerCase() === value;
    case "instrument": return peopleList(recording.personnel).some((person) => instrumentNames(person.instruments).some((instrument) => instrument.toLocaleLowerCase() === value));
    case "appearance": return recording.releaseAppearances.some((appearance) => (appearance.title + ", " + appearance.year).toLocaleLowerCase() === value);
    case "producer": return displayCredit(recording.producer).toLocaleLowerCase() === value;
    case "label": return displayCredit(recording.label).toLocaleLowerCase() === value;
    case "composer": return peopleList(recording.composer).some((person) => person.name.toLocaleLowerCase() === value);
    case "lyricist": return peopleList(recording.lyricist).some((person) => person.name.toLocaleLowerCase() === value);
    case "person": return [...peopleList(recording.personnel), ...peopleList(recording.composer), ...peopleList(recording.lyricist)]
      .some((person) => person.name.toLocaleLowerCase() === value);
  }
}
function FilterLink({ label, kind, value, onFilter }: {
  label: string; kind: Filter["kind"]; value: string; onFilter: (filter: Filter) => void;
}) {
  return <button className="atlas-filter-link" type="button" onClick={() => onFilter({ kind, value })}>{label}</button>;
}
function displayCredit(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map((item) => {
    if (typeof item === "string") return item;
    if (item && typeof item === "object" && "name" in item) return String((item as { name: string }).name);
    return "";
  }).filter(Boolean).join(", ");
  return "";
}

export default function AtlasApp() {
  const [query, setQuery] = useState("");
  const [activeFilter, setActiveFilter] = useState<Filter | null>(null);
  const [showFlagged, setShowFlagged] = useState(false);
  const [page, setPage] = useState(1);
  const [player, setPlayer] = useState<Recording | null>(null);
  const matchingTracks = useMemo(() => catalog.albums.flatMap((album) =>
    album.tracklist.flatMap((entry) => {
      const recording = recordingsById.get(entry.recordingId);
      if (!recording || (!showFlagged && (entry.flags?.length ?? 0) > 0) || !matchesFilter(recording, activeFilter) || !matchesSearch(recording, album, query.trim())) return [];
      return [{ album, entry, recording }];
    })
  ), [query, activeFilter, showFlagged]);
  const pageSize = 100;
  const pageCount = Math.max(1, Math.ceil(matchingTracks.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pageTracks = matchingTracks.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const visibleAlbums = useMemo(() => {
    const grouped = new Map<string, { album: Album; visibleTracks: { entry: AlbumTrack; recording: Recording }[] }>();
    for (const item of pageTracks) {
      const group = grouped.get(item.album.id) ?? { album: item.album, visibleTracks: [] };
      group.visibleTracks.push({ entry: item.entry, recording: item.recording });
      grouped.set(item.album.id, group);
    }
    return [...grouped.values()];
  }, [pageTracks]);
  const setFilter = (filter: Filter) => { setActiveFilter(filter); setQuery(""); setPage(1); };
  const pagination = (className = "") => pageCount > 1 ? (
    <nav className={"atlas-pagination " + className} aria-label="Track pages">
      <span>Tracks {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, matchingTracks.length)} of {matchingTracks.length}</span>
      <div>
        <button type="button" onClick={() => setPage(1)} disabled={currentPage === 1} aria-label="First page">«</button>
        <button type="button" onClick={() => setPage((value) => Math.max(1, value - 1))} disabled={currentPage === 1}>Previous</button>
        <strong>Page {currentPage} of {pageCount}</strong>
        <button type="button" onClick={() => setPage((value) => Math.min(pageCount, value + 1))} disabled={currentPage === pageCount}>Next</button>
        <button type="button" onClick={() => setPage(pageCount)} disabled={currentPage === pageCount} aria-label="Last page">»</button>
      </div>
    </nav>
  ) : null;

  return (
    <main className="atlas-shell">
      <header className="atlas-header">
        <div>
          <div className="atlas-eyebrow">Recording-first jazz catalogue</div>
          <h1>Jazz Recording Atlas</h1>
          <p>Browse recordings by album, or follow any song, artist, composer, lyricist or musician to find related recordings.</p>
        </div>
        <div className="atlas-count"><strong>{catalog.recordings.length}</strong><span>recordings</span></div>
      </header>

      <section className="atlas-controls" aria-label="Catalogue search and filters">
        <input aria-label="Search the catalogue" value={query}
          onChange={(event) => { setQuery(event.target.value); setActiveFilter(null); setPage(1); }}
          placeholder="Search songs, artists, composers, lyricists, musicians…" />
        {(query || activeFilter) && <button className="atlas-clear" type="button"
          onClick={() => { setQuery(""); setActiveFilter(null); }}>Clear filter</button>}
        {activeFilter && <span className="atlas-filter-state">Filtered by {activeFilter.kind}: {activeFilter.value}</span>}
        <label className="atlas-toggle"><input type="checkbox" checked={showFlagged} onChange={(event) => { setShowFlagged(event.target.checked); setPage(1); }} /> Show incomplete / non-standard tracks</label>
      </section>

      {visibleAlbums.length === 0 && <p className="atlas-empty">No recordings match this search.</p>}
      {pagination("atlas-pagination-top")}

      {visibleAlbums.map(({ album, visibleTracks }) => (
        <section className="atlas-album" key={album.id}>
          <header className="atlas-album-header">
            <div>
              <h2>{album.title}</h2>
              <p><span>{album.artist}</span>
                <span className="atlas-dot">·</span> Original release {album.originalReleaseYear || "year not found"}
                <span className="atlas-dot">·</span> {visibleTracks.length} {visibleTracks.length === 1 ? "track" : "tracks"}</p>
            </div>
            {album.sourceUrl && <a className="atlas-source-link" href={album.sourceUrl} target="_blank" rel="noreferrer">Album documentation ↗</a>}
          </header>
          {album.displayNote && <p className="atlas-album-note">{album.displayNote}</p>}

          <div className="atlas-track-list">
            {visibleTracks.map(({ entry, recording }) => (
              <article className="atlas-track" key={album.id + "-" + recording.id}>
                {entry.position === album.originalTrackCount + 1 && !query && !activeFilter &&
                  <div className="atlas-additions-divider">Additional recordings on later editions</div>}
                <div className="atlas-track-heading">
                  <span className="atlas-track-number">{entry.position}.</span>
                  <div className="atlas-track-title-wrap">
                    <FilterLink label={recording.title} kind="song"
                      value={recording.compositionKey || recording.title} onFilter={setFilter} />
                    {entry.isBonus && entry.fromReleaseLabel && <span className="atlas-edition-bubble">{entry.fromReleaseLabel}</span>}
                    {entry.flags?.map((flag) => <span className="atlas-flag-bubble" key={flag}>{flagLabel(flag)}</span>)}
                  </div>
                  <button className="atlas-play" type="button" onClick={() => setPlayer(recording)}
                    aria-label={"Play " + recording.title + " in the embedded player"}>
                    <span aria-hidden="true">▶</span> Play
                  </button>
                </div>

                <div className="atlas-metadata-grid">
                  <div className="atlas-field"><span className="atlas-field-label">Artist</span><div className="atlas-field-value">
                    <FilterLink label={recording.artist} kind="artist" value={recording.artist} onFilter={setFilter} />
                  </div></div>
                  <div className="atlas-field"><span className="atlas-field-label">Album and release year</span>
                    <div className="atlas-field-value"><FilterLink label={recording.primaryReleaseTitle} kind="primaryAlbum" value={recording.primaryReleaseTitle} onFilter={setFilter} />, <FilterLink label={recording.earliestReleaseYear} kind="releaseYear" value={recording.earliestReleaseYear} onFilter={setFilter} /></div></div>
                  <div className="atlas-field"><span className="atlas-field-label">Composer</span><div className="atlas-field-value">
                    {peopleList(recording.composer).length ? peopleList(recording.composer).map((person, i) => <span key={person.name + "-" + i}>{i > 0 && ", "}
                      <FilterLink label={formatPerson(person)} kind="composer" value={person.name} onFilter={setFilter} /></span>)
                      : <span className="atlas-muted">{recording.composerNote || "not found yet"}</span>}
                  </div></div>
                  <div className="atlas-field"><span className="atlas-field-label">Lyricist</span><div className="atlas-field-value">
                    {peopleList(recording.lyricist).length ? peopleList(recording.lyricist).map((person, i) =>
                      <span key={person.name + "-" + i}>{i > 0 && ", "}
                        <FilterLink label={formatPerson(person)} kind="lyricist" value={person.name} onFilter={setFilter} /></span>)
                      : <span className="atlas-muted">—</span>}
                  </div></div>
                  <div className="atlas-field"><span className="atlas-field-label">Duration</span>
                    <div className="atlas-field-value atlas-tabular"><FilterLink label={formatDuration(recording.durationMs)} kind="duration" value={String(recording.durationMs)} onFilter={setFilter} /></div></div>
                  <div className="atlas-field atlas-personnel"><span className="atlas-field-label">Personnel</span><div className="atlas-field-value atlas-personnel-groups">
                    {peopleList(recording.personnel).length ? (() => {
                      const groups = new Map<string, { label: string; order: number; people: Person[] }>();
                      const classify = (raw: string): [string, number] => {
                        const value = raw.toLocaleLowerCase().replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
                        if (/bass clarinet/.test(value)) return ["Bass clarinet", 2];
                        if (/\bflute\b|piccolo/.test(value)) return ["Flute", 0];
                        if (/\bclarinet\b/.test(value)) return ["Clarinet", 1];
                        if (/soprano sax/.test(value)) return ["Soprano saxophone", 3];
                        if (/alto sax/.test(value)) return ["Alto saxophone", 4];
                        if (/tenor sax/.test(value)) return ["Tenor saxophone", 5];
                        if (/baritone sax/.test(value)) return ["Baritone saxophone", 6];
                        if (/french horn|\bhorn\b/.test(value)) return ["French horn", 7];
                        if (/trumpet|cornet|flugelhorn/.test(value)) return ["Trumpet", 8];
                        if (/trombone/.test(value)) return ["Trombone", 9];
                        if (/\btuba\b/.test(value)) return ["Tuba", 10];
                        if (/\bpiano\b/.test(value)) return ["Piano", 11];
                        if (/keyboard|organ|harpsichord|celesta|synthesizer|clavinet|electric piano/.test(value)) return ["Other keyboard", 12];
                        if (/guitar/.test(value)) return ["Guitar", 13];
                        if (/bass/.test(value)) return ["Bass", 14];
                        if (/\bdrums?\b/.test(value)) return ["Drums", 15];
                        if (/percussion|vibraphone|marimba|xylophone|conga|bongo|timpani/.test(value)) return ["Other percussion", 16];
                        return [raw.trim() || "Unspecified", 17];
                      };
                      for (const person of peopleList(recording.personnel)) {
                        const instruments = instrumentNames(person.instruments);
                        for (const instrument of instruments.length ? instruments : ["Unspecified"]) {
                          const [label, order] = classify(instrument);
                          const group = groups.get(label) ?? { label, order, people: [] };
                          if (!group.people.some((item) => item.name === person.name)) group.people.push(person);
                          groups.set(label, group);
                        }
                      }
                      return [...groups.values()].sort((a, b) => a.order - b.order || a.label.localeCompare(b.label)).map((group) =>
                        <div className="atlas-personnel-row" key={group.label}>
                          <span className="atlas-instrument-name">{group.label}</span>
                          <div className="atlas-personnel-names">{group.people.map((person, index) =>
                            <div key={person.name + "-" + index}>
                              <FilterLink label={formatPerson(person)} kind="person" value={person.name} onFilter={setFilter} />
                              {instrumentNames(person.instruments).length > 1 && <span className="atlas-person-extra"> · {instrumentNames(person.instruments).filter((instrument) => classify(instrument)[0] !== group.label).join(", ")}</span>}
                            </div>)}</div>
                        </div>);
                    })() : <span className="atlas-muted">{recording.personnelStatus === "not_separately_credited" ? (recording.personnelNote || "No separate personnel credits listed") : "not found yet"}</span>}
                  </div></div>
                  <div className="atlas-field"><span className="atlas-field-label">Recording date</span>
                    <div className="atlas-field-value"><FilterLink label={recording.recordingDate || "not found yet"} kind="recordingDate" value={recording.recordingDate || "not found yet"} onFilter={setFilter} /></div></div>
                </div>

                <details className="atlas-more">
                  <summary>More metadata</summary>
                  <div className="atlas-more-grid">
                    <section><h3>Also appears on</h3>
                      {recording.releaseAppearances.length ? <ul>{recording.releaseAppearances.map((appearance, i) =>
                        <li key={appearance.title + "-" + appearance.year + "-" + i}>
                          <FilterLink label={appearance.title + ", " + appearance.year} kind="appearance" value={appearance.title + ", " + appearance.year} onFilter={setFilter} />
                          {appearance.format ? " · " + appearance.format : ""}</li>)}</ul>
                        : <p className="atlas-muted">No additional release appearances found.</p>}
                    </section>
                    <section><h3>Producer / label</h3>
                      <p>{displayCredit(recording.producer)
                        ? <FilterLink label={displayCredit(recording.producer)} kind="producer" value={displayCredit(recording.producer)} onFilter={setFilter} />
                        : "No producer credit collected."}</p>
                      <p>{displayCredit(recording.label)
                        ? <FilterLink label={displayCredit(recording.label)} kind="label" value={displayCredit(recording.label)} onFilter={setFilter} />
                        : "No label credit collected."}</p>
                    </section>
                    <section><h3>Other</h3>
                      {recording.variantLabel && <p>Version: {recording.variantLabel}</p>}
                      {recording.isrcs && recording.isrcs.length > 0 && <p>ISRC: {recording.isrcs.join(", ")}</p>}
                      <p>Recording MBID: <code>{recording.id}</code></p>
                      {recording.sources && recording.sources.length > 0 && <ul className="atlas-sources">
                        {recording.sources.map((source, i) => <li key={String(source.field) + "-" + i}>
                          <span>{source.field}: {source.source}{source.locator ? " — " + source.locator : ""}</span>
                          {source.url && <a href={source.url} target="_blank" rel="noreferrer">source ↗</a>}
                        </li>)}
                      </ul>}
                    </section>
                  </div>
                </details>
              </article>
            ))}
          </div>
        </section>
      ))}

      {pagination("atlas-pagination-bottom")}
      <footer className="atlas-footer">
        <span>Recording is the database unit; album editions provide the browsing context.</span>
        <span>{catalog.recordings.length} unique recording records</span>
      </footer>
      <aside className={"atlas-player" + (player ? " is-active" : "")} aria-label="Spotify playback">
        <div className="atlas-player-heading">
          <div><strong>{player ? player.title : "Jazz Recording Atlas player"}</strong>
            <span>{player ? artistList(player).join(" / ") : "Choose Play on a track to listen here."}</span></div>
          {player && <button type="button" onClick={() => setPlayer(null)} aria-label="Close player">×</button>}
        </div>
        {player && player.spotifyTrackId ? <iframe title={"Spotify player: " + player.title}
          src={"https://open.spotify.com/embed/track/" + encodeURIComponent(player.spotifyTrackId) + "?utm_source=generator&theme=0"}
          width="100%" height="80" frameBorder="0"
          allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" loading="lazy" />
          : <div className="atlas-player-status">{player ? "Spotify track ID unavailable for this recording." : "Playback stays on this page."}</div>}
      </aside>
    </main>
  );
}
