import { useMemo, useState } from "react";
import catalogJson from "./atlas-catalog.json";
import ReconciliationPreview from "./ReconciliationPreview";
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
type TrackItem = { album: Album; entry: AlbumTrack; recording: Recording };
type Suggestion = { value: string; label: string; detail: string; count: number };

const catalog = catalogJson as Catalog;
const recordingsById = new Map(catalog.recordings.map((recording) => [recording.id, recording]));

function peopleList(value: Person[] | string | undefined): Person[] {
  if (Array.isArray(value)) return value;
  if (typeof value === "string" && value.trim() && value.toLocaleLowerCase() !== "not found yet") return [{ name: value }];
  return [];
}
function instrumentNames(value: unknown): string[] {
  const fields = ["name", "label", "title", "display_name", "displayName", "instrument", "instrument_name", "instrumentName", "value", "text", "term", "entity", "type"];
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
  const instruments = includeInstruments && instrumentNames(person.instruments).length ? " — " + instrumentNames(person.instruments).join(", ") : "";
  return person.name + dates + instruments;
}

function personnelInstrumentRank(person: Person): number {
  const instruments = instrumentNames(person.instruments).map(normalize);
  const ranks: Array<[RegExp, number]> = [
    [/\b(flute|piccolo|alto flute)\b/, 0],
    [/\b(?<!bass )clarinet\b|\b(eb|e-flat) clarinet\b/, 1],
    [/\b(bass clarinet)\b/, 2],
    [/\b(soprano sax|soprano saxophone)\b/, 3],
    [/\b(alto sax|alto saxophone)\b/, 4],
    [/\b(tenor sax|tenor saxophone)\b/, 5],
    [/\b(baritone sax|baritone saxophone|bari sax)\b/, 6],
    [/\b(french horn|horn)\b/, 7],
    [/\b(trumpet|cornet|flugelhorn)\b/, 8],
    [/\b(trombone|bass trombone)\b/, 9],
    [/\b(tuba|sousaphone)\b/, 10],
    [/\b(piano)\b/, 11],
    [/\b(organ|keyboard|synthesizer|synth|electric piano|celesta|harpsichord)\b/, 12],
    [/\b(guitar|banjo|mandolin)\b/, 13],
    [/\b(bass|double bass|upright bass|electric bass|contrabass)\b/, 14],
    [/\b(drums|drum set|drum kit|trap set)\b/, 15],
    [/\b(percussion|vibraphone|marimba|xylophone|congas|bongos|timpani|tambourine|triangle)\b/, 16],
  ];
  const matches = instruments.flatMap((instrument) => {
    const match = ranks.find(([pattern]) => pattern.test(instrument));
    return match ? [match[1]] : [];
  });
  return matches.length ? Math.min(...matches) : 17;
}

function sortPersonnel(people: Person[]): Person[] {
  return people.map((person, index) => ({ person, index, rank: personnelInstrumentRank(person) }))
    .sort((a, b) => a.rank - b.rank || a.index - b.index)
    .map(({ person }) => person);
}
function normalize(value: string): string {
  return value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase().trim();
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
function matchesCategorySearch(recording: Recording, category: "personnel" | "writers" | "song", query: string): boolean {
  if (!query.trim()) return true;
  const terms = query.split(/[;,]+/).map((term) => normalize(term)).filter(Boolean);
  if (!terms.length) return true;
  let values: string[] = [];
  if (category === "personnel") {
    values = [recording.artist, ...artistList(recording), ...peopleList(recording.personnel).flatMap((person) => [person.name, formatPerson(person, true)])];
  } else if (category === "writers") {
    values = [...peopleList(recording.composer), ...peopleList(recording.lyricist)].map((person) => formatPerson(person));
  } else {
    values = [recording.title, recording.compositionKey];
  }
  const normalizedValues = values.map(normalize);
  return terms.every((term) => normalizedValues.some((value) => value.includes(term)));
}
function buildSuggestions(kind: "personnel" | "writers" | "song"): Suggestion[] {
  const suggestions = new Map<string, Suggestion>();
  for (const recording of catalog.recordings) {
    const seen = new Set<string>();
    const add = (value: string, label: string, detail: string) => {
      const key = normalize(value);
      if (!key || seen.has(key)) return;
      seen.add(key);
      const current = suggestions.get(key);
      if (current) current.count += 1;
      else suggestions.set(key, { value, label, detail, count: 1 });
    };
    if (kind === "personnel") {
      for (const artist of artistList(recording)) add(artist, artist, "Artist / group");
      for (const person of peopleList(recording.personnel)) add(person.name, person.name, formatPerson(person, true).replace(person.name, "").trim());
    } else if (kind === "writers") {
      for (const person of [...peopleList(recording.composer), ...peopleList(recording.lyricist)]) {
        add(person.name, person.name, person.lifeDates || "");
      }
    } else {
      add(recording.title, recording.title, "Track title");
    }
  }
  return [...suggestions.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}
const suggestionIndex = {
  personnel: buildSuggestions("personnel"),
  writers: buildSuggestions("writers"),
  song: buildSuggestions("song"),
};
const trackCount = catalog.albums.reduce((sum, album) => sum + album.tracklist.length, 0);
const personnelCount = new Set(catalog.recordings.flatMap((recording) => peopleList(recording.personnel).map((person) => normalize(person.name))).filter(Boolean)).size;

function shuffleTracks<T>(items: T[], seed: number): T[] {
  const shuffled = [...items];
  let state = seed >>> 0;
  const random = () => {
    state = (state + 0x6D2B79F5) | 0;
    let value = state;
    value = Math.imul(value ^ (value >>> 15), value | 1);
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61);
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
  for (let index = shuffled.length - 1; index > 0; index -= 1) {
    const swapIndex = Math.floor(random() * (index + 1));
    [shuffled[index], shuffled[swapIndex]] = [shuffled[swapIndex], shuffled[index]];
  }
  return shuffled;
}
function compareDates(a: string, b: string): number {
  const left = a && !/not found|unknown/i.test(a) ? a : "9999";
  const right = b && !/not found|unknown/i.test(b) ? b : "9999";
  return left.localeCompare(right);
}
function FilterLink({ label, kind, value, onFilter, className }: {
  label: string; kind: Filter["kind"]; value: string; onFilter: (filter: Filter) => void; className?: string;
}) {
  return <button className={className ?? "atlas-filter-link"} type="button" onClick={() => onFilter({ kind, value })}>{label}</button>;
}
function formatDuration(durationMs: number): string {
  if (!Number.isFinite(durationMs) || durationMs <= 0) return "not found yet";
  const totalSeconds = Math.floor(durationMs / 1000);
  const seconds = String(totalSeconds % 60).padStart(2, "0");
  const minutes = Math.floor(totalSeconds / 60);
  if (minutes >= 60) return Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0") + ":" + seconds;
  return minutes + ":" + seconds;
}

export default function AtlasApp() {
  const [personnelQuery, setPersonnelQuery] = useState("");
  const [writersQuery, setWritersQuery] = useState("");
  const [songQuery, setSongQuery] = useState("");
  const [activeSearch, setActiveSearch] = useState<"personnel" | "writers" | "song" | null>(null);
  const [activeFilter, setActiveFilter] = useState<Filter | null>(null);
  const [showFlagged, setShowFlagged] = useState(false);
  const [page, setPage] = useState(1);
  const [sortMode, setSortMode] = useState<"shuffle" | "title" | "release" | "recording">("shuffle");
  const [shuffleSeed, setShuffleSeed] = useState(() => Math.floor(Math.random() * 1000000000));
  const [player, setPlayer] = useState<Recording | null>(null);

  const matchingTracks = useMemo(() => {
    const found: TrackItem[] = catalog.albums.flatMap((album) =>
      album.tracklist.flatMap((entry) => {
        const recording = recordingsById.get(entry.recordingId);
        if (!recording || (!showFlagged && (entry.flags?.length ?? 0) > 0) ||
          (activeFilter && !matchesLegacyFilter(recording, activeFilter)) ||
          !matchesCategorySearch(recording, "personnel", personnelQuery) ||
          !matchesCategorySearch(recording, "writers", writersQuery) ||
          !matchesCategorySearch(recording, "song", songQuery)) return [];
        return [{ album, entry, recording }];
      })
    );
    if (sortMode === "title") {
      found.sort((a, b) => normalize(a.recording.title).localeCompare(normalize(b.recording.title)) || a.recording.id.localeCompare(b.recording.id));
    } else if (sortMode === "release") {
      found.sort((a, b) => compareDates(a.album.originalReleaseDate || a.recording.earliestReleaseYear, b.album.originalReleaseDate || b.recording.earliestReleaseYear) || a.recording.title.localeCompare(b.recording.title));
    } else if (sortMode === "recording") {
      found.sort((a, b) => compareDates(a.recording.recordingDate, b.recording.recordingDate) || a.recording.title.localeCompare(b.recording.title));
    } else {
      return shuffleTracks(found, shuffleSeed);
    }
    return found;
  }, [personnelQuery, writersQuery, songQuery, activeFilter, showFlagged, sortMode, shuffleSeed]);

  const pageSize = 100;
  const pageCount = Math.max(1, Math.ceil(matchingTracks.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pageTracks = matchingTracks.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const visibleAlbums = useMemo(() => {
    const groups: { album: Album; visibleTracks: { entry: AlbumTrack; recording: Recording }[] }[] = [];
    for (const item of pageTracks) {
      const last = groups[groups.length - 1];
      if (last && last.album.id === item.album.id) last.visibleTracks.push({ entry: item.entry, recording: item.recording });
      else groups.push({ album: item.album, visibleTracks: [{ entry: item.entry, recording: item.recording }] });
    }
    return groups;
  }, [pageTracks]);

  const anySearch = Boolean(personnelQuery.trim() || writersQuery.trim() || songQuery.trim() || activeFilter);
  const setFilter = (filter: Filter) => {
    setActiveFilter(filter);
    setPersonnelQuery(""); setWritersQuery(""); setSongQuery("");
    setActiveSearch(null); setPage(1);
  };
  const clearSearch = () => {
    setPersonnelQuery(""); setWritersQuery(""); setSongQuery("");
    setActiveFilter(null); setActiveSearch(null); setPage(1);
  };
  const suggestionsFor = (kind: "personnel" | "writers" | "song", query: string) => {
    const q = normalize(query);
    const ranked = q
      ? suggestionIndex[kind].filter((item) => normalize(item.label).includes(q))
      : suggestionIndex[kind];
    return ranked.slice(0, 5);
  };
  const chooseSuggestion = (kind: "personnel" | "writers" | "song", value: string) => {
    if (kind === "personnel") setPersonnelQuery(value);
    else if (kind === "writers") setWritersQuery(value);
    else setSongQuery(value);
    setActiveFilter(null); setActiveSearch(null); setPage(1);
  };
  const searchField = (kind: "personnel" | "writers" | "song", label: string, placeholder: string, value: string, setValue: (value: string) => void) => (
    <div className="atlas-search-field">
      <label htmlFor={"atlas-search-" + kind}>{label}</label>
      <input id={"atlas-search-" + kind} role="combobox" aria-autocomplete="list" aria-expanded={activeSearch === kind}
        aria-controls={"atlas-suggestions-" + kind} aria-label={label} value={value} placeholder={placeholder}
        onFocus={() => setActiveSearch(kind)}
        onChange={(event) => { setValue(event.target.value); setActiveFilter(null); setPage(1); setActiveSearch(kind); }} />
      {activeSearch === kind && <div className="atlas-suggestions" id={"atlas-suggestions-" + kind} role="listbox">
        {suggestionsFor(kind, value).map((item) => (
          <button key={item.value} type="button" role="option" className="atlas-suggestion"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => chooseSuggestion(kind, item.value)}>
            <span><strong>{item.label}</strong>{item.detail && <small>{item.detail}</small>}</span>
            <em>{item.count.toLocaleString()} hits</em>
          </button>
        ))}
        {suggestionsFor(kind, value).length === 0 && <span className="atlas-no-suggestions">No matching suggestions</span>}
      </div>}
    </div>
  );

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
    <main className="atlas-shell" onPointerDownCapture={(event) => {
      if (!(event.target as HTMLElement).closest(".atlas-search-field")) setActiveSearch(null);
    }}>
      <header className="atlas-header">
        <div>
          <div className="atlas-eyebrow">Recording-first jazz catalogue</div>
          <h1>Jazz Recording Atlas</h1>
          <p>Browse recordings by album, or follow any song, artist, composer, lyricist or musician to find related recordings.</p>
        </div>
        <div className="atlas-stats" aria-label="Catalogue totals">
          <div><strong>{trackCount.toLocaleString()}</strong><span>tracks listed</span></div>
          <div><strong>{catalog.albums.length.toLocaleString()}</strong><span>albums</span></div>
          <div><strong>{personnelCount.toLocaleString()}</strong><span>personnel cited</span></div>
        </div>
      </header>

      <ReconciliationPreview />

      <section className="atlas-controls" aria-label="Catalogue search and filters">
        <div className="atlas-search-grid">
          {searchField("personnel", "PERSONNEL", "Artist, group, or musician…", personnelQuery, setPersonnelQuery)}
          {searchField("writers", "COMPOSER / LYRICIST", "Composer or lyricist…", writersQuery, setWritersQuery)}
          {searchField("song", "SONG TITLE", "Track title…", songQuery, setSongQuery)}
        </div>
        <div className="atlas-control-row">
          <label className="atlas-sort-control">SORT
            <select value={sortMode} onChange={(event) => { setSortMode(event.target.value as typeof sortMode); setPage(1); }}>
              <option value="shuffle">Shuffle</option>
              <option value="title">A–Z (track title)</option>
              <option value="release">Release date (oldest first)</option>
              <option value="recording">Recording date (oldest first)</option>
            </select>
            {sortMode === "shuffle" && <button type="button" onClick={() => { setShuffleSeed((seed) => seed + 1); setPage(1); }}>Shuffle again</button>}
          </label>
          {(anySearch || activeSearch) && <button className="atlas-clear" type="button" onClick={clearSearch}>Clear search</button>}
          {anySearch && <strong className="atlas-results-count">{matchingTracks.length.toLocaleString()} results</strong>}
          {activeFilter && <span className="atlas-filter-state">Filtered by {activeFilter.kind}: {activeFilter.value}</span>}
          <label className="atlas-toggle"><input type="checkbox" checked={showFlagged} onChange={(event) => { setShowFlagged(event.target.checked); setPage(1); }} /> Show incomplete / non-standard tracks</label>
        </div>
      </section>

      {visibleAlbums.length === 0 && <p className="atlas-empty">No tracks match this search.</p>}
      {pagination("atlas-pagination-top")}

      <div className="atlas-table-scroll">
        <div className="atlas-table">
          <div className="atlas-column-header" role="row">
            <div>TRACK NAME</div><div>ARTIST, ALBUM, RELEASE DATE</div><div>DURATION</div>
            <div>COMPOSER</div><div>LYRICIST</div><div>RECORDING DATE</div>
          </div>
          {visibleAlbums.map(({ album, visibleTracks }, groupIndex) => (
            <section className="atlas-album" key={album.id + "-" + groupIndex}>
              {album.displayNote && <p className="atlas-album-note">{album.displayNote}</p>}
              <div className="atlas-track-list">
                {visibleTracks.map(({ entry, recording }) => (
                  <article className="atlas-track" key={album.id + "-" + recording.id}>
                    <div className="atlas-track-row">
                      <div className="atlas-track-main">
                        <div className="atlas-track-heading">
                          <span className="atlas-track-number">{entry.position}.</span>
                          <div className="atlas-track-title-wrap">
                            <FilterLink label={recording.title} kind="song" value={recording.compositionKey || recording.title} onFilter={setFilter} />
                            <button className="atlas-play atlas-inline-play" type="button" onClick={() => setPlayer(recording)}
                              aria-label={"Play " + recording.title + " in the embedded player"}><span aria-hidden="true">▶</span> Play</button>
                            {entry.flags?.map((flag) => <span className="atlas-flag-bubble" key={flag}>{flagLabel(flag)}</span>)}
                          </div>
                        </div>
                        <div className="atlas-personnel-more-row">
                          <div className="atlas-personnel-groups">
                            {peopleList(recording.personnel).length ? sortPersonnel(peopleList(recording.personnel)).map((person, index) => {
                              const instruments = instrumentNames(person.instruments);
                              return <div className="atlas-personnel-entry" key={person.name + "-" + index}>
                                <FilterLink label={person.name} kind="person" value={person.name} onFilter={setFilter} />
                                {person.lifeDates ? " (" + person.lifeDates + ")" : ""}
                                {" — "}<span className="atlas-instrument-name">{instruments.length ? instruments.join(", ") : "instrument not found yet"}</span>
                              </div>;
                            }) : <span className="atlas-muted">{recording.personnelStatus === "not_separately_credited" ? (recording.personnelNote || "No separate personnel credits listed") : "not found yet"}</span>}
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
                        </div>
                      </div>
                      <div className="atlas-table-cell atlas-artist-album-cell">
                        <FilterLink label={recording.artist} kind="artist" value={recording.artist} onFilter={setFilter} />, <em><FilterLink className="atlas-filter-link atlas-album-title-link" label={recording.primaryReleaseTitle} kind="primaryAlbum" value={recording.primaryReleaseTitle} onFilter={setFilter} /></em>
                        <span className="atlas-release-year"> ({recording.earliestReleaseYear ? <FilterLink label={recording.earliestReleaseYear} kind="releaseYear" value={recording.earliestReleaseYear} onFilter={setFilter} /> : "year unknown"})</span>
                        {entry.isBonus && entry.fromReleaseLabel && <div className="atlas-edition-note"><span className="atlas-edition-bubble">{entry.fromReleaseLabel}</span></div>}
                      </div>
                      <div className="atlas-table-cell atlas-duration-cell">
                        <FilterLink label={formatDuration(recording.durationMs)} kind="duration" value={String(recording.durationMs)} onFilter={setFilter} />
                      </div>
                      <div className="atlas-table-cell">
                        {peopleList(recording.composer).length ? peopleList(recording.composer).map((person, i) => <span className="atlas-credit-person" key={person.name + "-" + i}>
                          {i > 0 && ", "}<FilterLink label={formatPerson(person)} kind="composer" value={person.name} onFilter={setFilter} /></span>)
                          : <span className="atlas-muted">{recording.composerNote || "not found yet"}</span>}
                      </div>
                      <div className="atlas-table-cell">
                        {peopleList(recording.lyricist).length ? peopleList(recording.lyricist).map((person, i) => <span className="atlas-credit-person" key={person.name + "-" + i}>
                          {i > 0 && ", "}<FilterLink label={formatPerson(person)} kind="lyricist" value={person.name} onFilter={setFilter} /></span>)
                          : <span className="atlas-muted">—</span>}
                      </div>
                      <div className="atlas-table-cell atlas-recording-date-cell">
                        {recording.recordingDate && recording.recordingDate !== "not found yet" ? recording.recordingDate : <span className="atlas-muted">not found yet</span>}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>

      {pagination("atlas-pagination-bottom")}
      <footer className="atlas-footer">
        <span>Recording is the database unit; album editions provide the browsing context.</span>
        <span>{trackCount.toLocaleString()} tracks · {catalog.albums.length.toLocaleString()} albums · {personnelCount.toLocaleString()} personnel</span>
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

function matchesLegacyFilter(recording: Recording, filter: Filter): boolean {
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
