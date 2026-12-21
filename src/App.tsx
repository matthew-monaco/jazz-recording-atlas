// Main archive interface: browse artists, albums, tracks, and recording details.
// UI state and derived result sets live here; catalog records and their static types are in data.ts/types.ts.
import { useEffect, useMemo, useState } from "react";
import { Disc3, Search, ArrowUpDown, Play, ExternalLink, AudioLines, Star, BookmarkPlus } from "lucide-react";
import { recordings } from "./data";
import type { Recording, ReleaseAppearance, SessionEvidence, WorkCredit } from "./types";

type SortMode = "shuffle" | "title" | "recording" | "release";

const fmtDate = (v: string | null, p: string) => !v ? "Date unknown" : p === "year" ? v.slice(0, 4) : p === "month" ? v.slice(0, 7) : v;
const fmtDuration = (s: number | null) => s == null ? "—" : Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
const hash = (v: string) => { let h = 0; for (const c of v) h = Math.imul(31, h) + c.charCodeAt(0) | 0; return Math.abs(h); };
const normalize = (value: string) => value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const titleSortKey = (value: string) => {
  const normalized = value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase();
  const significant = normalized.replace(/^[^\p{L}\p{N}]+/u, "");
  return (/^\p{N}/u.test(significant) ? "0 " : "1 ") + significant;
};

type SearchSuggestion = { id: string; label: string; detail: string; count: number; matchKeys: string[] };
const personSuggestions: SearchSuggestion[] = (() => {
  const map = new Map<string, SearchSuggestion>();
  let seenInRecording = new Set<string>();
  const add = (id: string, label: string, detail: string, keys: string[]) => {
    const current = map.get(id);
    if (current) { if (!seenInRecording.has(id)) current.count += 1; current.matchKeys.push(...keys); if (!current.detail && detail) current.detail = detail; }
    else map.set(id, { id, label, detail, count: 1, matchKeys: keys });
    seenInRecording.add(id);
  };
  for (const r of recordings) {
    seenInRecording = new Set<string>();
    for (const artist of r.artistCredits ?? []) {
      if (artist.entityType === "group") add("group:" + (artist.groupId || normalize(artist.name)), artist.name, "Group", [artist.name]);
      else if (artist.entityType === "person") {
        const credit = r.credits.find(x => x.creditType === "performer" && ((artist.personId && x.personId === artist.personId) || normalize(x.name) === normalize(artist.name)));
        add("person:" + (artist.personId || credit?.personId || normalize(artist.name)), artist.name, [credit?.lifeDates, ...(credit?.instruments ?? [])].filter(Boolean).join(", "), [artist.name, ...(credit?.aliases ?? [])]);
      } else add("artist:" + normalize(artist.name), artist.name, "Artist", [artist.name]);
    }
    for (const credit of r.credits.filter(x => x.creditType === "performer")) {
      add("person:" + credit.personId, credit.name, [credit.lifeDates, ...credit.instruments].filter(Boolean).join(", "), [credit.name, ...credit.aliases]);
    }
  }
  return [...map.values()].sort((x,y) => y.count - x.count || x.label.localeCompare(y.label));
})();
const writerSuggestions: SearchSuggestion[] = (() => {
  const map = new Map<string, SearchSuggestion>();
  let seenInRecording = new Set<string>();
  const add = (credit: {personId: string; name: string; aliases?: string[]; lifeDates?: string}) => {
    const id = credit.personId || normalize(credit.name), current = map.get(id);
    if (current) { if (!seenInRecording.has(id)) current.count += 1; }
    else map.set(id, { id, label: credit.name, detail: credit.lifeDates ?? "", count: 1, matchKeys: [credit.name, ...(credit.aliases ?? [])] });
    seenInRecording.add(id);
  };
  for (const r of recordings) {
    seenInRecording = new Set<string>();
    for (const w of r.works ?? []) for (const x of w.credits) if (x.role === "composer" || x.role === "lyricist") add(x);
    for (const x of r.credits) if (x.creditType === "composer" || x.creditType === "lyricist") add(x);
  }
  return [...map.values()].sort((x,y) => y.count - x.count || x.label.localeCompare(y.label));
})();
const titleSuggestions: SearchSuggestion[] = (() => {
  const map = new Map<string, SearchSuggestion>();
  for (const r of recordings) {
    const key = normalize(r.title), current = map.get(key);
    if (current) current.count += 1;
    else map.set(key, { id: key, label: r.title, detail: "", count: 1, matchKeys: [r.title] });
  }
  return [...map.values()].sort((x,y) => y.count - x.count || x.label.localeCompare(y.label));
})();
const rankedSuggestions = (items: SearchSuggestion[], query: string) => {
  const q = normalize(query);
  if (!q) return [];
  return items.filter(x => [x.label, ...x.matchKeys].some(v => normalize(v).startsWith(q))).slice(0, 5);
};

const metadataCoverage = [
  { label: "Track", count: recordings.filter(r => Boolean(r.title?.trim())).length },
  { label: "Artist", count: recordings.filter(r => Boolean(r.artistCredits?.length || r.releaseAppearances?.some(a => a.artistCredits?.length))).length },
  { label: "Album", count: recordings.filter(r => r.releaseAppearances?.some(a => Boolean(a.title?.trim()))).length },
  { label: "Year", count: recordings.filter(r => r.releaseAppearances?.some(a => Boolean(a.date && /^\d{4}/.test(a.date)))).length },
  { label: "Duration", count: recordings.filter(r => r.releaseAppearances?.some(a => Number.isFinite(a.durationSeconds) && (a.durationSeconds ?? 0) > 0)).length },
  { label: "Personnel", count: recordings.filter(r => r.credits.some(c => c.creditType === "performer") || r.sessionEvidence?.some(s => s.personnelEntries?.length)).length },
  { label: "Recording dates", count: recordings.filter(r => Boolean(r.recordingDate.value)).length },
];


const workRoleLabel = (role: WorkCredit["role"]) => role === "composer" ? "Music" : role === "lyricist" ? "Lyrics" : role;

const instrumentOptions = Array.from(new Set(recordings.flatMap(recording => recording.credits
  .filter(credit => credit.creditType === "performer")
  .flatMap(credit => credit.instruments)
  .filter(Boolean)))).sort((a, b) => a.localeCompare(b));
// Discovery filters are populated only from catalog values that actually exist.
const recordingDecadeOptions = Array.from(new Set(recordings.flatMap(recording => {
  const year = recording.recordingDate.value?.slice(0, 4);
  return year && /^\d{4}$/.test(year) ? [String(Math.floor(Number(year) / 10) * 10)] : [];
}))).sort((a, b) => Number(b) - Number(a));
const releaseFormatOptions = Array.from(new Set(recordings.flatMap(recording =>
  (recording.releaseAppearances ?? []).flatMap(release => release.format?.trim() ? [release.format.trim()] : [])
))).sort((a, b) => a.localeCompare(b));

// Verified release families combine an original programme with later editions.
// Candidate/disputed links stay separate so uncertain discography relationships never leak into the public view.
type AlbumBrowseEntry = {
  releaseId: string; title: string; date: string | null; datePrecision: ReleaseAppearance["datePrecision"];
  label?: string | null; catalogNumber?: string | null; format?: string | null; country?: string | null;
  originalReleaseId: string; familyId?: string; familyVerified: boolean;
  artistCredits: NonNullable<ReleaseAppearance["artistCredits"]>;
  tracks: { recording: Recording; appearance: ReleaseAppearance }[];
  editions: { releaseId: string; title: string; date: string | null; format?: string | null; editionType?: string | null }[];
};
const albumBrowseEntries: AlbumBrowseEntry[] = (() => {
  const albums = new Map<string, AlbumBrowseEntry>();
  for (const recording of recordings) for (const appearance of recording.releaseAppearances ?? []) {
    if (!appearance.releaseId) continue;
    const verifiedFamily = Boolean(appearance.releaseFamilyId &&
      appearance.releaseFamilyStatus === "verified" &&
      appearance.releaseFamilyMemberStatus === "verified" &&
      appearance.releaseFamilyOriginalReleaseId);
    const albumKey = verifiedFamily ? appearance.releaseFamilyId! : appearance.releaseId;
    const originalReleaseId = verifiedFamily ? appearance.releaseFamilyOriginalReleaseId! : appearance.releaseId;
    const album = albums.get(albumKey) ?? {
      releaseId: albumKey, familyId: verifiedFamily ? appearance.releaseFamilyId! : undefined,
      title: verifiedFamily ? (appearance.releaseFamilyTitle || appearance.title) : appearance.title,
      date: appearance.date, datePrecision: appearance.datePrecision, label: appearance.label,
      catalogNumber: appearance.catalogNumber, format: appearance.format, country: appearance.country,
      originalReleaseId, familyVerified: verifiedFamily, artistCredits: appearance.artistCredits ?? [],
      tracks: [], editions: [],
    };
    if (!album.editions.some(edition => edition.releaseId === appearance.releaseId)) {
      album.editions.push({ releaseId: appearance.releaseId, title: appearance.title, date: appearance.date,
        format: appearance.format, editionType: appearance.releaseFamilyEditionType });
    }
    const trackKey = [recording.id, appearance.releaseId, appearance.discNumber, appearance.trackNumber].join(":");
    if (!album.tracks.some(track => [track.recording.id, track.appearance.releaseId, track.appearance.discNumber, track.appearance.trackNumber].join(":") === trackKey)) {
      album.tracks.push({ recording, appearance });
    }
    albums.set(albumKey, album);
  }
  return [...albums.values()].map(album => {
    const original = album.tracks.find(track => track.appearance.releaseId === album.originalReleaseId)?.appearance;
    return {
      ...album,
      date: original?.date ?? album.date, datePrecision: original?.datePrecision ?? album.datePrecision,
      label: original?.label ?? album.label, catalogNumber: original?.catalogNumber ?? album.catalogNumber,
      format: original?.format ?? album.format, country: original?.country ?? album.country,
      artistCredits: original?.artistCredits ?? album.artistCredits,
      editions: album.editions.sort((a,b) => (a.date ?? "9999").localeCompare(b.date ?? "9999")),
      tracks: album.tracks.sort((a,b) => a.appearance.discNumber - b.appearance.discNumber ||
        a.appearance.trackNumber - b.appearance.trackNumber || a.appearance.trackTitle.localeCompare(b.appearance.trackTitle)),
    };
  }).sort((a,b) => (a.date ?? "9999").localeCompare(b.date ?? "9999") || a.title.localeCompare(b.title));
})();
const releaseAvailabilityLabel = (appearance: ReleaseAppearance) => {
  const year = appearance.date?.slice(0,4) || "date unknown";
  const format = /\bcd\b/i.test(appearance.format || "") ? "CD" :
    /vinyl|record|lp/i.test(appearance.format || "") ? "vinyl" :
    (appearance.releaseFamilyEditionType || "reissue").replace("_"," ");
  return "Available in " + year + " " + format + " release";
};

type SessionBrowseEntry = { sessionId: string; date: string | null; datePrecision: SessionEvidence["datePrecision"]; location: string | null; venue: string | null; leader: string | null; personnelRoster: string | null; source: string; sourceUrl: string | null; sourceLocator: string | null; confidence: SessionEvidence["confidence"]; reviewStatus: string; matchStatus: string; matchRationale: string; tracks: { recording: Recording; evidence: SessionEvidence }[] };
const sessionBrowseEntries: SessionBrowseEntry[] = (() => {
  const sessions = new Map<string, SessionBrowseEntry>();
  for (const recording of recordings) for (const evidence of recording.sessionEvidence ?? []) {
    const session = sessions.get(evidence.sessionId) ?? {
      sessionId: evidence.sessionId, date: evidence.date, datePrecision: evidence.datePrecision,
      location: evidence.location, venue: evidence.venue, leader: evidence.leader,
      personnelRoster: evidence.personnelRoster, source: evidence.source, sourceUrl: evidence.sourceUrl,
      sourceLocator: evidence.sourceLocator, confidence: evidence.confidence, reviewStatus: evidence.reviewStatus,
      matchStatus: evidence.reviewStatus, matchRationale: evidence.matchRationale, tracks: [],
    };
    if (!session.tracks.some(track => track.recording.id === recording.id && track.evidence.trackTitle === evidence.trackTitle)) session.tracks.push({ recording, evidence });
    sessions.set(evidence.sessionId, session);
  }
  return [...sessions.values()].map(session => ({...session, tracks: session.tracks.sort((a,b) => (a.evidence.trackPosition ?? "").localeCompare(b.evidence.trackPosition ?? "", undefined, {numeric:true}) || a.evidence.trackTitle.localeCompare(b.evidence.trackTitle))})).sort((a,b) => (a.date ?? "9999").localeCompare(b.date ?? "9999") || (a.leader ?? "").localeCompare(b.leader ?? ""));
})();

const personnelFor = (recording: Recording) =>
  recording.credits.filter(c => c.creditType === "performer");

const arrangersFor = (recording: Recording) => {
  const credits = [
    ...(recording.works ?? []).flatMap(work => work.credits.filter(credit => credit.role === "arranger")),
    ...recording.credits.filter(credit => credit.creditType === "arranger").map(credit => ({
      personId: credit.personId, name: credit.name, lifeDates: credit.lifeDates,
    })),
  ];
  const seen = new Set<string>();
  return credits.filter(credit => {
    const key = credit.personId || normalize(credit.name);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};


const releaseDateSortKey = (value: string | null) => {
  if (!value) return "9999-99-99";
  const parts = value.split("-");
  return [parts[0] ?? "9999", (parts[1] ?? "00").padStart(2, "0"), (parts[2] ?? "00").padStart(2, "0")].join("-");
};

const sortedReleaseAppearancesFor = (recording: Recording) =>
  (recording.releaseAppearances ?? []).slice().sort((a, b) =>
    releaseDateSortKey(a.date).localeCompare(releaseDateSortKey(b.date)) ||
    a.title.localeCompare(b.title) || a.releaseId.localeCompare(b.releaseId) ||
    a.discNumber - b.discNumber || a.trackNumber - b.trackNumber
  );

const releaseDateInterval = (appearance: ReleaseAppearance): [string, string] | null => {
  if (!appearance.date) return null;
  const parts = appearance.date.split("-");
  if (parts.length < 1 || parts.length > 3 || !/^\d{4}$/.test(parts[0])) return null;
  const year = parts[0];
  if (parts.length === 1 || appearance.datePrecision === "year") return [year + "-01-01", year + "-12-31"];
  if (!/^\d{2}$/.test(parts[1]) || Number(parts[1]) < 1 || Number(parts[1]) > 12) return null;
  const month = parts[1];
  if (parts.length === 2 || appearance.datePrecision === "month") {
    const lastDay = new Date(Date.UTC(Number(year), Number(month), 0)).getUTCDate();
    return [year + "-" + month + "-01", year + "-" + month + "-" + String(lastDay).padStart(2, "0")];
  }
  if (!/^\d{2}$/.test(parts[2])) return null;
  const exact = year + "-" + month + "-" + parts[2];
  return [exact, exact];
};

const firstReleaseAppearanceFor = (recording: Recording) => {
  const dated = sortedReleaseAppearancesFor(recording)
    .map(appearance => ({ appearance, interval: releaseDateInterval(appearance) }))
    .filter((item): item is { appearance: ReleaseAppearance; interval: [string, string] } => item.interval !== null);
  // A partial date can overlap another release's date. Only call an album
  // "first" when its entire possible date range precedes every other one.
  return dated.find(candidate =>
    dated.every(other => other === candidate || candidate.interval[1] < other.interval[0])
  )?.appearance ?? null;
};

const laterReleaseAppearancesFor = (recording: Recording) => {
  const appearances = sortedReleaseAppearancesFor(recording);
  const first = firstReleaseAppearanceFor(recording);
  return first ? appearances.filter(appearance => appearance !== first) : appearances;
};

const releaseArtistCreditsFor = (recording: Recording) => {
  const seen = new Set<string>();
  return (recording.releaseAppearances ?? []).flatMap(appearance => appearance.artistCredits ?? []).filter(credit => {
    const key = credit.personId || credit.groupId || normalize(credit.name);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};

const artistsFor = (recording: Recording, firstAppearance = firstReleaseAppearanceFor(recording)) => {
  const recordingArtists = recording.artistCredits ?? [];
  return recordingArtists.length ? recordingArtists : (firstAppearance?.artistCredits ?? releaseArtistCreditsFor(recording));
};

const formatSessionRoster = (raw: string | null) => {
  if (!raw) return "";
  try {
    const decoded = JSON.parse(raw);
    const roster = Array.isArray(decoded) ? decoded : decoded.personnel ?? decoded.musicians ?? [];
    if (Array.isArray(roster) && roster.length) {
      return roster.map(item => typeof item === "string" ? item : [item.name, item.instrument].filter(Boolean).join(" — ")).filter(Boolean).join(" · ");
    }
  } catch {
    // Some sources provide a prose roster rather than structured JSON.
  }
  return raw;
};

const releaseYearLabel = (date: string | null) => date ? date.slice(0, 4) : "year unknown";


export default function App() {
  const [artistInput, setArtistInput] = useState("");
  const [selectedArtists, setSelectedArtists] = useState<SearchSuggestion[]>([]);
  const [writerInput, setWriterInput] = useState("");
  const [selectedWriters, setSelectedWriters] = useState<SearchSuggestion[]>([]);
  const [titleQuery, setTitleQuery] = useState("");
  const [instrumentFilter, setInstrumentFilter] = useState("all");
  const [recordingDecade, setRecordingDecade] = useState("all");
  const [releaseLabelQuery, setReleaseLabelQuery] = useState("");
  const [releaseFormat, setReleaseFormat] = useState("all");
  const [sort, setSort] = useState<SortMode>("title");
  const [shuffleSeed, setShuffleSeed] = useState(0);
  const [page, setPage] = useState(1);
  const [player, setPlayer] = useState<Recording | null>(null);
  const [verified, setVerified] = useState(false);
  const [selectedPersonId, setSelectedPersonId] = useState<string | null>(null);
  const [selectedRecording, setSelectedRecording] = useState<Recording | null>(null);
  // Visitor-owned collections stay in this browser; no account or server-side profile is required.
  const [savedState, setSavedState] = useState<{favorites: string[]; lists: {id:string;name:string;recordingIds:string[]}[] }>(() => {
    try { const raw = localStorage.getItem("jazz-atlas-personal-library-v1"); if (raw) { const parsed = JSON.parse(raw); return { favorites: Array.isArray(parsed.favorites) ? parsed.favorites : [], lists: Array.isArray(parsed.lists) ? parsed.lists : [] }; } } catch { /* Ignore unavailable or malformed local storage. */ }
    return { favorites: [], lists: [] };
  });
  const [showFavoritesOnly, setShowFavoritesOnly] = useState(false);
  const [newListName, setNewListName] = useState("");
  const [activeListId, setActiveListId] = useState("");
  useEffect(() => { try { localStorage.setItem("jazz-atlas-personal-library-v1", JSON.stringify(savedState)); } catch { /* Private browsing or storage limits may disable persistence. */ } }, [savedState]);
  const isFavorite = (id:string) => savedState.favorites.includes(id);
  const toggleFavorite = (id:string) => setSavedState(old => ({...old, favorites: old.favorites.includes(id) ? old.favorites.filter(x=>x!==id) : [...old.favorites,id]}));
  const createListeningList = () => { const name = newListName.trim(); if (!name) return; const id = "list-" + Date.now().toString(36); setSavedState(old=>({...old,lists:[...old.lists,{id,name,recordingIds:[]}]})); setActiveListId(id); setNewListName(""); };
  const toggleListRecording = (listId:string, recordingId:string) => setSavedState(old=>({...old,lists:old.lists.map(list=>list.id!==listId?list:{...list,recordingIds:list.recordingIds.includes(recordingId)?list.recordingIds.filter(x=>x!==recordingId):[...list.recordingIds,recordingId]})}));
  const activeList = savedState.lists.find(list=>list.id===activeListId) ?? null;
  const [albumQuery, setAlbumQuery] = useState("");
  const [selectedAlbumId, setSelectedAlbumId] = useState<string | null>(null);
  const [sessionQuery, setSessionQuery] = useState("");
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const sessionMatches = sessionBrowseEntries.filter(session => !sessionQuery || normalize([session.date ?? "", session.leader ?? "", session.location ?? "", session.venue ?? "", session.source, ...session.tracks.map(track => track.evidence.trackTitle)].join(" ")).includes(normalize(sessionQuery))).slice(0, 12);
  const selectedSession = sessionBrowseEntries.find(session => session.sessionId === selectedSessionId) ?? null;
  const albumMatches = albumBrowseEntries.filter(album => !albumQuery || normalize([album.title, ...album.artistCredits.map(artist => artist.name), album.label ?? "", album.catalogNumber ?? ""].join(" ")).includes(normalize(albumQuery))).slice(0, 12);
  const selectedAlbum = albumBrowseEntries.find(album => album.releaseId === selectedAlbumId) ?? null;
  const selectedPersonRecordings = useMemo(() => selectedPersonId ? recordings.filter(r => r.credits.some(c => c.creditType === "performer" && c.personId === selectedPersonId)) : [], [selectedPersonId]);
  const selectedPerson = selectedPersonRecordings.flatMap(r => r.credits).find(c => c.personId === selectedPersonId && c.creditType === "performer");
  const selectedPersonInstruments = [...new Set(selectedPersonRecordings.flatMap(r => r.credits.filter(c => c.personId === selectedPersonId && c.creditType === "performer").flatMap(c => c.instruments)))].sort((x, y) => x.localeCompare(y));
  const selectedPersonCollaborators = useMemo(() => {
    if (!selectedPersonId) return [];
    const collaborators = new Map<string, { personId: string; name: string; lifeDates?: string; instruments: Set<string>; recordingIds: Set<string>; verifiedIds: Set<string> }>();
    for (const recording of selectedPersonRecordings) {
      const ownCredit = recording.credits.find(c => c.personId === selectedPersonId && c.creditType === "performer");
      if (!ownCredit) continue;
      for (const credit of recording.credits) {
        if (credit.creditType !== "performer" || !credit.personId || credit.personId === selectedPersonId) continue;
        const current = collaborators.get(credit.personId) ?? {
          personId: credit.personId, name: credit.name, lifeDates: credit.lifeDates,
          instruments: new Set<string>(), recordingIds: new Set<string>(), verifiedIds: new Set<string>(),
        };
        credit.instruments.forEach(instrument => current.instruments.add(instrument));
        current.recordingIds.add(recording.id);
        if (ownCredit.sourceStatus === "verified" && credit.sourceStatus === "verified") current.verifiedIds.add(recording.id);
        collaborators.set(credit.personId, current);
      }
    }
    return [...collaborators.values()].map(x => ({
      ...x, instruments: [...x.instruments].sort(), count: x.recordingIds.size, verifiedCount: x.verifiedIds.size,
    })).sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)).slice(0, 15);
  }, [selectedPersonId, selectedPersonRecordings]);
  const selectedPersonGroups = useMemo(() => {
    if (!selectedPersonId) return [];
    const groups = new Map<string, { name: string; count: number }>();
    for (const recording of selectedPersonRecordings) {
      for (const artist of recording.artistCredits ?? []) {
        if (artist.entityType !== "group") continue;
        const key = artist.groupId || normalize(artist.name);
        const current = groups.get(key) ?? { name: artist.name, count: 0 };
        current.count += 1;
        groups.set(key, current);
      }
    }
    return [...groups.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)).slice(0, 10);
  }, [selectedPersonId, selectedPersonRecordings]);
  const personLink = (personId: string, name: string, suffix = "") => <button className="person-link" onClick={() => { setSelectedPersonId(personId); window.scrollTo({ top: 0, behavior: "smooth" }); }} title={"View " + name + " profile"}>{name}{suffix}</button>;


  const artistMatches = (r: Recording, selected: SearchSuggestion) => {
    const keys = new Set<string>();
    for (const x of r.artistCredits ?? []) keys.add((x.entityType === "group" ? "group:" + (x.groupId || normalize(x.name)) : x.entityType === "person" ? "person:" + (x.personId || normalize(x.name)) : "artist:" + normalize(x.name)));
    for (const x of r.credits.filter(x => x.creditType === "performer")) keys.add("person:" + x.personId);
    return keys.has(selected.id) || selected.matchKeys.some(k => [...(r.artistCredits ?? []).map(x => x.name), ...r.credits.filter(x => x.creditType === "performer").flatMap(x => [x.name, ...x.aliases])].some(v => normalize(v) === normalize(k)));
  };
  const writerMatches = (r: Recording, selected: SearchSuggestion) => {
    const credits = [...(r.works ?? []).flatMap(w => w.credits.filter(x => x.role === "composer" || x.role === "lyricist")), ...r.credits.filter(x => x.creditType === "composer" || x.creditType === "lyricist")];
    return credits.some(x => x.personId === selected.id || normalize(x.name) === normalize(selected.label) || (x.aliases ?? []).some(alias => selected.matchKeys.some(k => normalize(alias) === normalize(k))));
  };
  const artistOptions = rankedSuggestions(personSuggestions, artistInput).filter(x => !selectedArtists.some(s => s.id === x.id));
  const writerOptions = rankedSuggestions(writerSuggestions, writerInput).filter(x => !selectedWriters.some(s => s.id === x.id));
  const titleOptions = rankedSuggestions(titleSuggestions, titleQuery).filter(x => normalize(x.label) !== normalize(titleQuery)).slice(0, 5);

  const visible = useMemo(() => {
    const rows = recordings.filter(r => (!showFavoritesOnly || isFavorite(r.id)) && selectedArtists.every(x => artistMatches(r, x)) && selectedWriters.every(x => writerMatches(r, x)) && (!titleQuery || normalize(r.title).includes(normalize(titleQuery))) && (!verified || r.reviewStatus === "verified") && (instrumentFilter === "all" || r.credits.some(c => c.creditType === "performer" && c.instruments.includes(instrumentFilter))) && (recordingDecade === "all" || (r.recordingDate.value != null && String(Math.floor(Number(r.recordingDate.value.slice(0, 4)) / 10) * 10) === recordingDecade)) && (!releaseLabelQuery || (r.releaseAppearances ?? []).some(release => release.label && normalize(release.label).includes(normalize(releaseLabelQuery)))) && (releaseFormat === "all" || (r.releaseAppearances ?? []).some(release => release.format?.trim() === releaseFormat)));
    if (sort === "shuffle") return [...rows].sort((a, b) => hash(shuffleSeed + ":" + a.id) - hash(shuffleSeed + ":" + b.id) || a.id.localeCompare(b.id));
    return [...rows].sort((a, b) => {
      if (sort === "title") {
        return titleSortKey(a.title).localeCompare(titleSortKey(b.title), undefined, {numeric:true}) ||
          a.id.localeCompare(b.id);
      }
      const aDate = (sort === "recording" ? a.recordingDate.value : a.earliestReleaseDate.value) ?? "9999";
      const bDate = (sort === "recording" ? b.recordingDate.value : b.earliestReleaseDate.value) ?? "9999";
      return aDate.localeCompare(bDate) ||
        titleSortKey(a.title).localeCompare(titleSortKey(b.title), undefined, {numeric:true}) ||
        a.id.localeCompare(b.id);
    });
  }, [selectedArtists, selectedWriters, titleQuery, instrumentFilter, recordingDecade, releaseLabelQuery, releaseFormat, sort, verified, shuffleSeed, showFavoritesOnly, savedState.favorites]);

  const pageSize = 100;
  const pageCount = Math.max(1, Math.ceil(visible.length / pageSize));
  const pageRecordings = visible.slice((page - 1) * pageSize, page * pageSize);
  useEffect(() => { setPage(1); }, [selectedArtists, selectedWriters, titleQuery, instrumentFilter, recordingDecade, releaseLabelQuery, releaseFormat, sort, verified, shuffleSeed, showFavoritesOnly, savedState.favorites]);

  return <main className="app-shell">
    <header className="topbar"><a className="brand" href="#top"><span className="brand-mark"><AudioLines size={19}/></span><span>JAZZ RECORDING <b>ATLAS</b></span></a><div className="top-meta"><span className="live-dot"/><span>AN OPEN DISCOGRAPHY PROJECT</span><a href="https://github.com/matthew-monaco/jazz-recording-atlas" target="_blank" rel="noreferrer">GITHUB <ExternalLink size={12}/></a></div></header>
    <section className="hero" id="top"><div className="hero-stats"><div><strong>{recordings.length.toLocaleString()}</strong><span>RECORDINGS INDEXED</span></div><div><strong>{new Set(recordings.flatMap(r => r.credits.filter(c => c.creditType === "performer").map(c => c.personId))).size.toLocaleString()}</strong><span>MUSICIANS CREDITED</span></div><div><strong>{recordings.filter(r => r.reviewStatus === "verified").length.toLocaleString()}</strong><span>REVIEWED ENTRIES</span></div></div></section>
    <section className="coverage-overview" aria-label="Metadata coverage inventory">
      <div className="section-heading"><div><div className="eyebrow">METADATA INVENTORY <span className="eyebrow-line"/></div><h2>What the archive knows<span className="accent">.</span></h2></div><div className="archive-count">FIELD COVERAGE ACROSS {recordings.length.toLocaleString()} RECORDINGS</div></div>
      <div className="coverage-grid">{metadataCoverage.map(item => <article className="coverage-card" key={item.label}><strong>{item.count.toLocaleString()}</strong><span>{item.label}</span><small>{recordings.length ? Math.round(item.count / recordings.length * 100) : 0}% of recordings</small></article>)}</div>
    </section>
    <section className="album-browser" aria-label="Browse albums and releases">
      <div className="section-heading"><div><div className="eyebrow">RELEASE INDEX <span className="eyebrow-line"/></div><h2>Browse albums<span className="accent">.</span></h2></div><div className="archive-count">{albumBrowseEntries.length.toLocaleString()} RELEASES</div></div>
      <p className="album-browser-note">Browse original album programmes and verified additional recordings discovered on later editions. Unverified edition relationships remain separate until reviewed.</p>
      <div className="album-search"><Search size={16}/><input value={albumQuery} onChange={e => setAlbumQuery(e.target.value)} placeholder="Search album, artist, label, or catalog number…" aria-label="Search albums"/></div>
      <div className="album-browser-grid"><div className="album-results">{albumMatches.length ? albumMatches.map(album => <button key={album.releaseId} className={"album-result" + (selectedAlbumId === album.releaseId ? " selected" : "")} onClick={() => setSelectedAlbumId(album.releaseId)}><span><b>{album.title}</b><small>{album.artistCredits.map(artist => artist.name).join(" / ") || "Artist not listed"} · {releaseYearLabel(album.date)}{album.familyVerified ? " · release family" : ""}</small></span><em>{album.tracks.filter(track => track.appearance.releaseId === album.originalReleaseId).length} original tracks</em></button>) : <p className="detail-empty">No releases match that search.</p>}</div>
      <div className="album-detail">{selectedAlbum ? <><div className="eyebrow">ALBUM DETAILS · ORIGINAL PROGRAMME</div><h3>{selectedAlbum.title}</h3><p>{selectedAlbum.artistCredits.map(artist => artist.name).join(" / ") || "Release artist not documented"}</p><div className="album-facts">{[fmtDate(selectedAlbum.date, selectedAlbum.datePrecision), selectedAlbum.label, selectedAlbum.catalogNumber, selectedAlbum.format, selectedAlbum.country].filter(Boolean).join(" · ") || "Album details incomplete"}</div><ol className="album-track-list">{selectedAlbum.tracks.filter(track => track.appearance.releaseId === selectedAlbum.originalReleaseId).map(({recording,appearance}) => <li key={recording.id + ":" + appearance.releaseId + ":" + appearance.discNumber + ":" + appearance.trackNumber}><span className="album-track-number">{appearance.discNumber > 1 ? appearance.discNumber + "." : ""}{appearance.trackNumber}</span><button onClick={() => { setSelectedRecording(recording); window.scrollTo({top:0,behavior:"smooth"}); }}>{appearance.trackTitle || recording.title}</button><small>{appearance.trackTitle !== recording.title ? "Catalog recording: " + recording.title + " · " : ""}{fmtDuration(appearance.durationSeconds)}</small></li>)}</ol>{selectedAlbum.familyVerified && (() => { const originalIds = new Set(selectedAlbum.tracks.filter(track => track.appearance.releaseId === selectedAlbum.originalReleaseId).map(track => track.recording.id)); const bonus = selectedAlbum.tracks.filter(track => track.appearance.releaseId !== selectedAlbum.originalReleaseId && !originalIds.has(track.recording.id) && track.appearance.releaseFamilyStatus === "verified" && track.appearance.releaseFamilyMemberStatus === "verified"); const grouped = new Map<string, { recording: Recording; appearances: ReleaseAppearance[] }>(); for (const item of bonus) { const current = grouped.get(item.recording.id) ?? { recording: item.recording, appearances: [] }; if (!current.appearances.some(appearance => appearance.releaseId === item.appearance.releaseId)) current.appearances.push(item.appearance); grouped.set(item.recording.id,current); } return grouped.size ? <><div className="eyebrow bonus-track-heading">ADDITIONAL TRACKS ON LATER RELEASES</div><ol className="album-track-list bonus-track-list">{[...grouped.values()].map(({recording,appearances}) => <li key={"bonus:"+recording.id}><span className="album-track-number">+</span><button onClick={() => { setSelectedRecording(recording); window.scrollTo({top:0,behavior:"smooth"}); }}>{appearances[0].trackTitle || recording.title}</button>{appearances.sort((a,b) => (a.date || "9999").localeCompare(b.date || "9999")).map(appearance => <span className="bonus-release-tag" key={appearance.releaseId}>{releaseAvailabilityLabel(appearance)}</span>)}<small>{appearances[0].trackTitle !== recording.title ? "Catalog recording: " + recording.title + " · " : ""}{fmtDuration(appearances[0].durationSeconds)}</small></li>)}</ol></> : null; })()}</> : <p className="detail-empty">Choose a release to inspect its track listing and available edition metadata.</p>}</div></div>
      <div className="session-browser"><div className="eyebrow">SOURCE-BACKED SESSION INDEX</div><h3>Browse recording sessions</h3><p className="album-browser-note">These are specialist-discography session records linked to catalog recordings as candidates or review items. Session rosters remain session-scoped; they are not copied onto individual track personnel.</p><div className="album-search"><Search size={16}/><input value={sessionQuery} onChange={e => setSessionQuery(e.target.value)} placeholder="Search date, leader, location, source, or track…" aria-label="Search recording sessions"/></div><div className="album-browser-grid"><div className="album-results">{sessionMatches.length ? sessionMatches.map(session => <button key={session.sessionId} className={"album-result" + (selectedSessionId === session.sessionId ? " selected" : "")} onClick={() => setSelectedSessionId(session.sessionId)}><span><b>{session.leader || "Session leader unknown"} · {fmtDate(session.date,session.datePrecision)}</b><small>{[session.location,session.venue,session.source].filter(Boolean).join(" · ")}</small></span><em>{session.tracks.length} linked</em></button>) : <p className="detail-empty">No linked session records match that search.</p>}</div><div className="album-detail">{selectedSession ? <><div className="eyebrow">SESSION EVIDENCE · {selectedSession.matchStatus.replace("_"," ")}</div><h3>{selectedSession.leader || "Session leader unknown"}</h3><div className="album-facts">{[fmtDate(selectedSession.date,selectedSession.datePrecision),selectedSession.location,selectedSession.venue,selectedSession.source,"confidence: "+selectedSession.confidence].filter(Boolean).join(" · ")}</div>{selectedSession.personnelRoster && <p><b>Source roster:</b> {selectedSession.personnelRoster}</p>}<p>{selectedSession.matchRationale}</p><ol className="album-track-list">{selectedSession.tracks.map(({recording,evidence},i)=><li key={recording.id+":"+i}><span className="album-track-number">{evidence.trackPosition || i+1}</span><button onClick={() => {setSelectedRecording(recording);window.scrollTo({top:0,behavior:"smooth"});}}>{evidence.trackTitle || recording.title}</button><small>Matched catalog recording: {recording.title} · {evidence.matchStatus.replace("_"," ")} · {evidence.sourceLocator || evidence.trackLocator || "source locator not supplied"}</small></li>)}</ol>{selectedSession.sourceUrl && <p><a href={selectedSession.sourceUrl} target="_blank" rel="noreferrer">Open source session report ↗</a>{selectedSession.sourceLocator ? " · "+selectedSession.sourceLocator : ""}</p>}</> : <p className="detail-empty">Choose a source-backed session record to inspect its date, location, roster, track links, and provenance.</p>}</div></div><p className="album-browser-note">Candidate links and session dates are evidence leads, not accepted facts. Unmatched source tracks remain in the review queue and are not presented here as canonical recordings.</p></div>
    </section>
    {selectedPersonId && selectedPerson ? <section className="person-profile"><button className="text-button profile-back" onClick={() => setSelectedPersonId(null)}>← Back to archive</button><div className="eyebrow">MUSICIAN PROFILE <span className="eyebrow-line"/></div><h2>{selectedPerson.name}<span className="accent">.</span></h2>{selectedPerson.lifeDates && <p className="profile-life-dates">{selectedPerson.lifeDates}</p>}<div className="profile-stats"><div><strong>{selectedPersonRecordings.length}</strong><span>RECORDINGS CREDITED</span></div><div><strong>{selectedPersonInstruments.length}</strong><span>INSTRUMENTS</span></div></div>{selectedPersonInstruments.length > 0 && <p className="profile-instruments"><span className="credit-label">INSTRUMENTS</span>{selectedPersonInstruments.join(" · ")}</p>}<div className="collaboration-grid"><section className="collaboration-panel"><h3>Frequent collaborators</h3><p className="collaboration-note">Musicians credited on the same catalog recordings. Candidate credits are included but are not treated as verified session personnel.</p>{selectedPersonCollaborators.length ? <ol className="collaborator-list">{selectedPersonCollaborators.map(person => <li key={person.personId}><button className="collaborator-link" onClick={() => { setSelectedPersonId(person.personId); window.scrollTo({ top: 0, behavior: "smooth" }); }}><span><b>{person.name}</b><small>{person.lifeDates ?? ""}{person.instruments.length ? (person.lifeDates ? " · " : "") + person.instruments.join(", ") : ""}</small></span><em>{person.count} shared {person.count === 1 ? "recording" : "recordings"}{person.verifiedCount ? " · " + person.verifiedCount + " verified" : ""}</em></button></li>)}</ol> : <p className="collaboration-empty">No other performer credits share these catalog entries yet.</p>}</section><section className="collaboration-panel"><h3>Associated groups</h3><p className="collaboration-note">Groups appearing in this musician’s album-artist credits.</p>{selectedPersonGroups.length ? <ul className="group-list">{selectedPersonGroups.map(group => <li key={group.name}><b>{group.name}</b><span>{group.count} {group.count === 1 ? "recording" : "recordings"}</span></li>)}</ul> : <p className="collaboration-empty">No group credits currently listed.</p>}</section></div><h3>Recordings in the archive</h3><div className="profile-recordings">{selectedPersonRecordings.slice().sort((x,y) => (x.recordingDate.value ?? "9999").localeCompare(y.recordingDate.value ?? "9999")).map(r => { const credit = r.credits.find(c => c.personId === selectedPersonId && c.creditType === "performer"); return <article key={r.id}><b>{r.title}</b><span>{fmtDate(r.recordingDate.value, r.recordingDate.precision)} · {credit?.instruments.join(", ") || "Instrument not specified"} · {r.reviewStatus.replace("_", " ")}</span></article>; })}</div></section> : null}
    {selectedRecording && <section className="recording-detail" aria-label="Recording details">
      <button className="text-button detail-back" onClick={() => setSelectedRecording(null)}>← Back to results</button>
      <div className="eyebrow">RECORDING DETAIL <span className="eyebrow-line"/></div>
      <h2>{selectedRecording.title}<span className="accent">.</span></h2>
      <div className="detail-facts">
        <div><span>RECORDING DATE</span><b>{fmtDate(selectedRecording.recordingDate.value, selectedRecording.recordingDate.precision)}</b><small>{selectedRecording.recordingDate.confidence} confidence{selectedRecording.recordingDate.note ? " · " + selectedRecording.recordingDate.note : ""}</small></div>
        <div><span>EARLIEST KNOWN RELEASE DATE</span><b>{fmtDate(selectedRecording.earliestReleaseDate.value, selectedRecording.earliestReleaseDate.precision)}</b><small>{selectedRecording.earliestReleaseDate.confidence} confidence{selectedRecording.earliestReleaseDate.note ? " · " + selectedRecording.earliestReleaseDate.note : ""}</small></div>
        <div><span>DURATION</span><b>{fmtDuration(selectedRecording.durationSeconds)}</b><small>{selectedRecording.reviewStatus.replace("_", " ")}</small></div>
        <div><span>GENRES</span><b>{selectedRecording.genres.length ? selectedRecording.genres.join(" · ") : "Not specified"}</b><small>{selectedRecording.label ? "Label: " + selectedRecording.label : "Label not listed"}</small></div>
      </div>
      <div className="detail-columns">
        <section className="detail-panel"><h3>Artist</h3><ul>{artistsFor(selectedRecording).length ? artistsFor(selectedRecording).map((artist,i)=><li key={artist.name+":"+i}><b>{artist.name}</b></li>) : <li>Artist not yet listed</li>}</ul></section>
        <section className="detail-panel"><h3>Personnel</h3><ul>{personnelFor(selectedRecording).length ? personnelFor(selectedRecording).map((credit,i)=><li key={credit.personId+":"+i}><b>{credit.personId && !credit.personId.startsWith("album-artist:") ? personLink(credit.personId,credit.name) : credit.name}</b><span>{credit.instruments.join(", ") || "Instrument not specified"} · {credit.sourceStatus}</span>{credit.sourceEvidence?.length ? <div className="credit-evidence">{credit.sourceEvidence.map((evidence,j)=><small key={evidence.source+":"+j}>{evidence.url ? <a href={evidence.url} target="_blank" rel="noreferrer">{evidence.source}</a> : evidence.source} · {evidence.status} · {evidence.confidence}{evidence.locator ? " · "+evidence.locator : ""}{evidence.notes ? " · "+evidence.notes : ""}</small>)}</div> : null}</li>) : <li>Personnel not yet listed</li>}</ul></section>
        {selectedRecording.sessionEvidence?.some(e=>e.personnelEntries?.length) ? <section className="detail-panel"><h3>Personnel for this recording</h3>{selectedRecording.sessionEvidence.filter(e=>e.personnelEntries?.length).map((e,i)=><article className="detail-work" key={e.sessionId+":"+i}><b>{e.personnelEntries!.filter(p=>p.appliesToTrack !== false).map(p=>p.name+" — "+p.instrument).join(" · ")}</b><span>{e.date ? "Recorded "+fmtDate(e.date,e.datePrecision) : "Recording date not precisely established"} · {e.source} · track-filtered session personnel</span>{e.sessionNotes?.length ? <small>{e.sessionNotes.map(note=>typeof note==="string" ? note : [note.recordedText ? "Recorded: "+note.recordedText : "",note.studio ? "Studio: "+note.studio : "",note.producer ? "Producer: "+note.producer : ""].filter(Boolean).join(" · ")).filter(Boolean).join(" · ")}</small> : null}{e.sourceUrl ? <small><a href={e.sourceUrl} target="_blank" rel="noreferrer">Source section: {e.sourceLocator || "Personnel"}</a></small> : null}<small>This is session-level evidence, not confirmation that every listed musician played on this specific track.</small></article>)}</section> : null}{arrangersFor(selectedRecording).length > 0 && <section className="detail-panel"><h3>Arranger</h3><ul>{arrangersFor(selectedRecording).map((credit,i)=><li key={credit.personId+":"+i}><b>{credit.name}</b><span>Arrangement credit</span></li>)}</ul></section>}
      </div>
      {(selectedRecording.works?.length || selectedRecording.credits.some(c=>c.creditType==="composer"||c.creditType==="lyricist")) ? <section className="detail-panel detail-wide"><h3>Musical works and authorship</h3>{(selectedRecording.works ?? []).map(work=><article className="detail-work" key={work.id}><b>{work.title}</b><span>{work.credits.map(c=>workRoleLabel(c.role)+": "+c.name+(c.lifeDates ? " "+c.lifeDates : "")+" · "+c.sourceStatus).join(" · ") || "No work credits listed"}</span></article>)}{selectedRecording.credits.filter(c=>c.creditType==="composer"||c.creditType==="lyricist").map((c,i)=><article className="detail-work" key={c.personId+":"+i}><b>{c.name}</b><span>{c.creditType} · {c.sourceStatus}</span></article>)}</section> : null}
      <section className="detail-panel detail-wide"><h3>Release history</h3>{selectedRecording.releaseAppearances?.length ? <div className="release-history">{selectedRecording.releaseAppearances.slice().sort((a,b)=>(a.date ?? "9999").localeCompare(b.date ?? "9999")).map(release=><article key={release.releaseId+":"+release.discNumber+":"+release.trackNumber}><div><b>{release.title}</b><span>{fmtDate(release.date,release.datePrecision)} · {release.format || "Format unknown"}{release.country ? " · "+release.country : ""}</span></div><small>{release.label || "Label unknown"}{release.catalogNumber ? " · "+release.catalogNumber : ""} · Disc {release.discNumber}, track {release.trackNumber}{release.trackTitle && release.trackTitle !== selectedRecording.title ? " · "+release.trackTitle : ""}</small>{release.fieldEvidence?.some(e=>["original_release_year","release_date","label","catalog_number","producer","studio","recorded_period"].includes(e.field)) ? <div className="credit-evidence">{release.fieldEvidence.filter(e=>["original_release_year","release_date","label","catalog_number","producer","studio","recorded_period"].includes(e.field)).map((evidence,j)=><small key={evidence.field+":"+evidence.source+":"+j}>{evidence.url ? <a href={evidence.url} target="_blank" rel="noreferrer">{evidence.source}</a> : evidence.source} · {evidence.field}: {evidence.value} · {evidence.status} · {evidence.confidence}{evidence.locator ? " · "+evidence.locator : ""}{evidence.notes ? " · "+evidence.notes : ""}</small>)}</div> : null}</article>)}</div> : <p className="detail-empty">No release appearances are recorded yet.</p>}</section>
      {selectedRecording.wikipediaEvidence?.length ? <section className="detail-panel detail-wide"><h3>Wikipedia album-page research</h3><div className="release-history">{selectedRecording.wikipediaEvidence.map((evidence,i) => {
        const citations = [...new Set([...Object.values(evidence.releaseContext.citations ?? {}).flat(), ...(evidence.trackContext.citations ?? [])])].filter(value => value.startsWith("http"));
        return <article className="wiki-evidence-item" key={evidence.source.pageId + ":" + evidence.source.revisionId + ":" + evidence.trackContext.tracklistIndex + ":" + i}>
          <div><b>{evidence.releaseContext.releaseTitle} · {evidence.trackContext.title}</b><span>Tracklist {evidence.trackContext.tracklistIndex} · {evidence.trackContext.matchStatus} · Wikipedia revision {evidence.source.revisionId}</span></div>
          <small>Album-level context: {[
            evidence.releaseContext.released ? "released " + evidence.releaseContext.released : "",
            evidence.releaseContext.recordedPeriod ? "album recorded period " + evidence.releaseContext.recordedPeriod : "",
            evidence.releaseContext.studio ? "studio " + evidence.releaseContext.studio : "",
            evidence.releaseContext.label ? "label " + evidence.releaseContext.label : "",
            evidence.releaseContext.producer ? "producer " + evidence.releaseContext.producer : "",
          ].filter(Boolean).join(" · ") || "No album-level fields supplied."}</small>
          <small>Release-track context: {[
            evidence.trackContext.releaseTrackLength ? "duration " + evidence.trackContext.releaseTrackLength : "",
            evidence.trackContext.writerText ? "writer " + evidence.trackContext.writerText : "",
            evidence.trackContext.composerText ? "music " + evidence.trackContext.composerText : "",
            evidence.trackContext.lyricistText ? "lyrics " + evidence.trackContext.lyricistText : "",
            evidence.trackContext.arrangerText ? "arranger " + evidence.trackContext.arrangerText : "",
          ].filter(Boolean).join(" · ") || "No track-level fields supplied."}</small>
          <div className="wiki-evidence-links"><a href={evidence.source.url} target="_blank" rel="noreferrer">Wikipedia revision source</a>{citations.length ? <span> · Cited sources: {citations.map((url,j) => <a key={url} href={url} target="_blank" rel="noreferrer">{j + 1}{j < citations.length - 1 ? ", " : ""}</a>)}</span> : null}</div>
          <small>{evidence.scopeNotes.join(" ")}</small>
        </article>;
      })}</div></section> : null}
      <section className="detail-panel detail-wide"><h3>Sources and provenance</h3><p>{selectedRecording.provenance.length ? selectedRecording.provenance.join(" · ") : "No provenance notes listed."}</p><div className="detail-source-status">Catalog review: <b>{selectedRecording.reviewStatus.replace("_"," ")}</b></div></section>
      <button className="detail-play" onClick={() => setPlayer(selectedRecording)}><Play size={14} fill="currentColor"/> Select in player</button>
    </section>}
    <section className="archive-section"><div className="section-heading"><div><div className="eyebrow">THE ARCHIVE <span className="eyebrow-line"/></div><h2>Find a recording<span className="accent">.</span></h2></div><div className="archive-count">{visible.length.toLocaleString()} RESULTS</div></div>
      <div className="search-grid">
        <div className="autocomplete-field"><label>ARTISTS</label><div className="search-box"><Search size={17}/><div className="selected-chips">{selectedArtists.map(x => <button key={x.id} className="search-chip" onClick={() => setSelectedArtists(old => old.filter(y => y.id !== x.id))}>{x.label} <span>×</span></button>)}<input value={artistInput} onChange={e => setArtistInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && artistOptions[0]) { setSelectedArtists(old => [...old, artistOptions[0]]); setArtistInput(""); } }} placeholder="Find performers or groups…" aria-label="Search artists"/></div></div>{artistOptions.length > 0 && <div className="suggestion-list">{artistOptions.map(x => <button key={x.id} onClick={() => { setSelectedArtists(old => [...old, x]); setArtistInput(""); }}><span><b>{x.label}</b>{x.detail && <small>{x.detail}</small>}</span><em>{x.count.toLocaleString()} recordings</em></button>)}</div>}</div>
        <div className="autocomplete-field"><label>COMPOSERS / LYRICISTS</label><div className="search-box"><Search size={17}/><div className="selected-chips">{selectedWriters.map(x => <button key={x.id} className="search-chip" onClick={() => setSelectedWriters(old => old.filter(y => y.id !== x.id))}>{x.label} <span>×</span></button>)}<input value={writerInput} onChange={e => setWriterInput(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && writerOptions[0]) { setSelectedWriters(old => [...old, writerOptions[0]]); setWriterInput(""); } }} placeholder="Find composers or lyricists…" aria-label="Search composers and lyricists"/></div></div>{writerOptions.length > 0 && <div className="suggestion-list">{writerOptions.map(x => <button key={x.id} onClick={() => { setSelectedWriters(old => [...old, x]); setWriterInput(""); }}><span><b>{x.label}</b>{x.detail && <small>{x.detail}</small>}</span><em>{x.count.toLocaleString()} recordings</em></button>)}</div>}</div>
        <div className="autocomplete-field"><label>SONG NAME</label><div className="search-box"><Search size={17}/><input value={titleQuery} onChange={e => setTitleQuery(e.target.value)} placeholder="Find a song title…" aria-label="Search song titles"/>{titleQuery && <button className="clear-search" onClick={() => setTitleQuery("")}>×</button>}</div>{titleOptions.length > 0 && <div className="suggestion-list">{titleOptions.map(x => <button key={x.id} onClick={() => setTitleQuery(x.label)}><span><b>{x.label}</b></span><em>{x.count.toLocaleString()} appearances</em></button>)}</div>}</div>
      </div>
      <section className="personal-library" aria-label="Personal listening library">
        <div className="personal-library-heading"><div><div className="eyebrow">YOUR PRIVATE CRATE</div><h3>Save discoveries<span className="accent">.</span></h3><p>Favorites and listening lists are stored only in this browser.</p></div><button className={"library-filter" + (showFavoritesOnly ? " active" : "")} onClick={()=>setShowFavoritesOnly(v=>!v)}><Star size={14} fill={showFavoritesOnly ? "currentColor" : "none"}/> {showFavoritesOnly ? "Showing favorites" : "Show favorites"} <span>{savedState.favorites.length}</span></button></div>
        <div className="list-creator"><input value={newListName} onChange={e=>setNewListName(e.target.value)} onKeyDown={e=>{if(e.key==="Enter")createListeningList();}} placeholder="Name a listening list…" aria-label="New listening list name"/><button onClick={createListeningList} disabled={!newListName.trim()}>Create list</button><select aria-label="Choose listening list" value={activeListId} onChange={e=>setActiveListId(e.target.value)}><option value="">Choose a list</option>{savedState.lists.map(list=><option key={list.id} value={list.id}>{list.name} ({list.recordingIds.length})</option>)}</select></div>
        {activeList && <div className="active-list-summary"><b>{activeList.name}</b><span>{activeList.recordingIds.length} saved recordings</span><button onClick={()=>setShowFavoritesOnly(false)}>Browse full catalog</button></div>}
      </section>
      <div className="toolbar">
        <label className="instrument-filter"><span>INSTRUMENT</span><select value={instrumentFilter} onChange={e => setInstrumentFilter(e.target.value)} aria-label="Filter by instrument"><option value="all">All instruments</option>{instrumentOptions.map(instrument => <option key={instrument} value={instrument}>{instrument}</option>)}</select></label>
        <div className="sort-control-wrap"><div className="sort-control"><ArrowUpDown size={15}/><select value={sort} onChange={e => setSort(e.target.value as SortMode)} aria-label="Sort recordings"><option value="title">A–Z title</option><option value="recording">Recording date</option><option value="release">First release</option><option value="shuffle">Shuffle</option></select></div>{sort === "shuffle" && <button className="shuffle-again" onClick={() => setShuffleSeed(seed => seed + 1)}><span aria-hidden="true">↻</span> Shuffle again</button>}</div>
        {recordingDecadeOptions.length > 0 && <label className="instrument-filter"><span>DECADE</span><select value={recordingDecade} onChange={e => setRecordingDecade(e.target.value)} aria-label="Filter by recording decade"><option value="all">All decades</option>{recordingDecadeOptions.map(decade => <option key={decade} value={decade}>{decade}s</option>)}</select></label>}
        <label className="instrument-filter"><span>LABEL</span><input value={releaseLabelQuery} onChange={e => setReleaseLabelQuery(e.target.value)} placeholder="Any label" aria-label="Filter by release label"/></label>
        {releaseFormatOptions.length > 0 && <label className="instrument-filter"><span>FORMAT</span><select value={releaseFormat} onChange={e => setReleaseFormat(e.target.value)} aria-label="Filter by release format"><option value="all">All formats</option>{releaseFormatOptions.map(format => <option key={format} value={format}>{format}</option>)}</select></label>}
        <label className="verified-toggle"><input type="checkbox" checked={verified} onChange={e => setVerified(e.target.checked)}/><span>Reviewed only</span></label>
      </div>
      {(artistInput || writerInput || selectedArtists.length || selectedWriters.length || titleQuery || instrumentFilter !== "all" || recordingDecade !== "all" || releaseLabelQuery || releaseFormat !== "all" || verified) && <button className="text-button clear-all-filters" onClick={() => { setArtistInput(""); setWriterInput(""); setSelectedArtists([]); setSelectedWriters([]); setTitleQuery(""); setInstrumentFilter("all"); setRecordingDecade("all"); setReleaseLabelQuery(""); setReleaseFormat("all"); setVerified(false); }}>Clear all filters →</button>}
      {visible.length === 0 ? <div className="empty-state"><div className="empty-icon"><Disc3 size={34} strokeWidth={1.2}/></div><div className="eyebrow">THE FIRST GROOVE IS LOADING</div><h3>{(artistInput || writerInput || titleQuery || selectedArtists.length || selectedWriters.length) ? "No recordings match those filters." : "The archive is being assembled."}</h3><p>{(artistInput || writerInput || titleQuery || selectedArtists.length || selectedWriters.length) ? "Try adjusting or removing one of the selected filters." : "The site is live, and its data foundation is in place. The next stage is importing source discographies, reconciling duplicate recordings, and reviewing track-level personnel before entries appear here."}</p>{(titleQuery || selectedArtists.length || selectedWriters.length) && <button className="text-button" onClick={() => { setTitleQuery(""); setSelectedArtists([]); setSelectedWriters([]); }}>Clear search →</button>}<div className="pipeline"><div className="pipeline-step done"><span>01</span><div><b>Recording-first data model</b><small>Separate works, performances, and releases</small></div><i>READY</i></div><div className="pipeline-step active"><span>02</span><div><b>Source ingestion & reconciliation</b><small>Bulk discographies, credits, dates, provenance</small></div><i>IN PROGRESS</i></div><div className="pipeline-step"><span>03</span><div><b>Spotify matching & playback</b><small>Candidate matching, review, persistent player</small></div><i>PLANNED</i></div></div></div> : <div className="recording-list">{pageRecordings.map((r, i) => {
        const performers = personnelFor(r);
        const arrangers = arrangersFor(r);
        const firstAppearance = firstReleaseAppearanceFor(r);
        const recordingArtistList = r.artistCredits ?? [];
        const releaseArtistList = firstAppearance?.artistCredits ?? [];
        const artistList = artistsFor(r, firstAppearance);
        const differingReleaseArtists = recordingArtistList.length > 0
          ? releaseArtistList.filter(releaseArtist => !recordingArtistList.some(recordingArtist =>
              (releaseArtist.personId && recordingArtist.personId && releaseArtist.personId === recordingArtist.personId) ||
              (releaseArtist.groupId && recordingArtist.groupId && releaseArtist.groupId === recordingArtist.groupId) ||
              normalize(releaseArtist.name) === normalize(recordingArtist.name)))
          : [];
        const recordingDates = [...new Set([
          r.recordingDate.value ? fmtDate(r.recordingDate.value, r.recordingDate.precision) : "",
          ...(r.sessionEvidence ?? []).map(session => session.date ? fmtDate(session.date, session.datePrecision) : ""),
        ].filter(Boolean))];
        const laterAppearances = laterReleaseAppearancesFor(r);
        const releaseMetadata = (r.releaseAppearances ?? []).flatMap(a => [
          ...(a.labels ?? []).map(label => label.name),
          a.label,
          a.catalogNumber,
          a.format,
          a.country,
          ...(a.genres ?? []),
          ...(a.styles ?? []),
          ...(a.identifiers ?? []).map(identifier => identifier.type + ": " + identifier.value),
        ]).filter((value): value is string => Boolean(value));
        const producers = [
          ...(r.wikipediaEvidence ?? []).map(e => e.releaseContext.producer).filter((value): value is string => Boolean(value)),
          ...r.credits.filter(credit => credit.creditType === "producer").map(credit => credit.name),
        ];
        const engineers = r.credits.filter(credit => credit.creditType === "engineer").map(credit => credit.name);
        const extraMetadata = [...new Set([...releaseMetadata, ...producers, ...engineers])];
        const hasMoreInfo = laterAppearances.length > 0 || extraMetadata.length > 0 ||
          differingReleaseArtists.length > 0 || Boolean(r.provenance.length) || Boolean(r.wikipediaEvidence?.length) || Boolean(r.sessionEvidence?.length);
        return <article className="record-row" key={r.id}>
          <span className="row-index">{String((page - 1) * pageSize + i + 1).padStart(3, "0")}</span>
          <div className="row-save-actions"><button className={"save-recording" + (isFavorite(r.id) ? " saved" : "")} onClick={()=>toggleFavorite(r.id)} aria-label={(isFavorite(r.id)?"Remove ":"Add ") + r.title + (isFavorite(r.id)?" from favorites":" to favorites")} title={isFavorite(r.id)?"Remove favorite":"Add favorite"}><Star size={15} fill={isFavorite(r.id) ? "currentColor" : "none"}/></button>{activeList && <button className={"save-recording" + (activeList.recordingIds.includes(r.id) ? " saved" : "")} onClick={()=>toggleListRecording(activeList.id,r.id)} aria-label={(activeList.recordingIds.includes(r.id)?"Remove from ":"Add to ")+activeList.name} title={(activeList.recordingIds.includes(r.id)?"Remove from ":"Add to ")+activeList.name}><BookmarkPlus size={15}/></button>}</div>
          <button className="row-play" onClick={() => setPlayer(r)} aria-label={"Select " + r.title}><Play size={15} fill="currentColor"/></button>
          <div className="record-main">
            <h3><button className="record-title-link" onClick={() => { setSelectedRecording(r); window.scrollTo({ top: 0, behavior: "smooth" }); }} aria-label={"View recording details for " + r.title}>{r.title}<span aria-hidden="true"> ↗</span></button></h3>
            <p className="record-artist"><span className="credit-label">ARTIST</span>{artistList.map(c => c.name).join(" / ") || "Artist not listed"}</p>
            <p className="record-first-appearance"><span className="credit-label">ALBUM</span>{firstAppearance?.title || (r.releaseAppearances?.length ? "Album chronology unclear" : "Not yet documented")}</p>
            <p className="record-first-appearance"><span className="credit-label">YEAR</span>{releaseYearLabel(firstAppearance?.date ?? r.earliestReleaseDate.value)}</p>
            <p className="record-personnel"><span className="credit-label">PERSONNEL</span>{performers.length ? performers.map((credit, index) => <span key={credit.personId + ":" + index}>{index ? " · " : ""}{personLink(credit.personId, credit.name, (credit.lifeDates ? " " + credit.lifeDates : "") + (credit.instruments.length ? ", " + credit.instruments.join(", ") : "") + (credit.sourceStatus === "candidate" ? " · candidate" : ""))}</span>) : "Personnel pending"}{arrangers.length > 0 ? <span className="record-arrangers"> · Arranger: {arrangers.map(credit => credit.name).join(", ")}</span> : null}</p>
            {recordingDates.length > 0 && <p className="record-first-appearance"><span className="credit-label">RECORDING DATES</span>{recordingDates.join(" · ")}</p>}
            {hasMoreInfo && <details className="track-more-info">
              <summary>More information</summary>
              {differingReleaseArtists.length > 0 && <section><h4>Album edition artist</h4><p>{differingReleaseArtists.map(credit => credit.name).join(" / ")}</p></section>}
              {laterAppearances.length > 0 && <section><h4>{firstAppearance ? "Later album appearances" : "Album appearances · chronology unclear"}</h4><ul>{laterAppearances.map(appearance => <li key={appearance.releaseId + ":" + appearance.discNumber + ":" + appearance.trackNumber}>
                <b>{appearance.title}</b> ({releaseYearLabel(appearance.date)}){appearance.label ? " · " + appearance.label : ""}{appearance.catalogNumber ? " · " + appearance.catalogNumber : ""}{appearance.format ? " · " + appearance.format : ""}{appearance.country ? " · " + appearance.country : ""} · Disc {appearance.discNumber}, track {appearance.trackNumber}{appearance.trackTitle && appearance.trackTitle !== r.title ? " · listed as “" + appearance.trackTitle + "”" : ""}
              </li>)}</ul></section>}
              {producers.length > 0 && <section><h4>Producer credits</h4><p>{[...new Set(producers)].join(" · ")}</p></section>}{engineers.length > 0 && <section><h4>Engineering credits</h4><p>{[...new Set(engineers)].join(" · ")}</p></section>}
              {extraMetadata.length > 0 && <section><h4>Additional album details</h4><p>{[...new Set(releaseMetadata)].join(" · ") || "No additional release fields."}</p></section>}
              {r.sessionEvidence?.length ? <section><h4>Recording session evidence</h4><ul>{r.sessionEvidence.map((session, index) => <li key={session.sessionId + ":" + index}>
                <b>{session.leader || "Session leader not listed"}</b>{session.date ? " · " + fmtDate(session.date, session.datePrecision) : ""}{session.location ? " · " + session.location : ""}{session.venue ? " · " + session.venue : ""} · Track assignment: {session.trackTitle}{session.trackPosition ? " (#" + session.trackPosition + ")" : ""} · {session.source} · {session.matchStatus} · {session.confidence}{session.personnelRoster ? " · Session roster: " + formatSessionRoster(session.personnelRoster) : ""} · <a href={session.sourceUrl || "#"} target="_blank" rel="noreferrer">source</a>{session.sourceLocator ? " · " + session.sourceLocator : ""}{session.matchRationale ? " · " + session.matchRationale : ""}
              </li>)}</ul></section> : null}
              {r.wikipediaEvidence?.length ? <section><h4>Additional source notes</h4><ul>{r.wikipediaEvidence.map((e, index) => <li key={e.source.pageId + ":" + e.source.revisionId + ":" + index}>
                {e.releaseContext.releaseTitle}: {[e.releaseContext.recordedPeriod ? "recorded " + e.releaseContext.recordedPeriod : "", e.releaseContext.studio ? "studio " + e.releaseContext.studio : "", e.releaseContext.venue ? "venue " + e.releaseContext.venue : ""].filter(Boolean).join(" · ") || "Album research available"} · <a href={e.source.url} target="_blank" rel="noreferrer">source</a>
              </li>)}</ul></section> : null}
              {r.provenance.length > 0 && <section><h4>Sources</h4><p>{r.provenance.join(" · ")}</p></section>}
            </details>}
          </div>
          <div className="record-duration">{fmtDuration(r.durationSeconds)}</div>
          <span className={"review-pill " + r.reviewStatus}>{r.reviewStatus === "verified" ? "REVIEWED" : r.reviewStatus === "candidate" ? "CANDIDATE" : "NEEDS REVIEW"}</span>
        </article>;
      })}</div>}
      {visible.length > 0 && <nav className="pagination" aria-label="Recording pages"><span>Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, visible.length)} of {visible.length.toLocaleString()}</span><div><button disabled={page === 1} onClick={() => { setPage(p => Math.max(1, p - 1)); window.scrollTo({ top: 0, behavior: "smooth" }); }}>← Previous</button><span>Page {page} of {pageCount}</span><button disabled={page >= pageCount} onClick={() => { setPage(p => Math.min(pageCount, p + 1)); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Next →</button></div></nav>}
    </section>
    <footer className="footer"><div className="footer-brand">JAZZ RECORDING <b>ATLAS</b></div><a href="https://github.com/matthew-monaco/jazz-recording-atlas">OPEN SOURCE ↗</a></footer>
    <div className={"player-dock" + (player?.spotify.status === "matched" && player.spotify.trackId ? " has-spotify-embed" : "")}><div className="player-art"><Disc3 size={22}/></div><div className="player-info"><b>{player?.title ?? "Select a recording to begin"}</b><span>{player ? player.credits.filter(c => c.creditType === "performer").map(c => c.name).join(" · ") || "Personnel not yet listed" : "Your listening session lives here"}</span></div>{player?.spotify.status === "matched" && player.spotify.trackId ? <iframe className="spotify-frame" title={"Spotify player: " + player.title} src={"https://open.spotify.com/embed/track/" + player.spotify.trackId + "?utm_source=generator&theme=0"} width="100%" height="152" frameBorder="0" allowFullScreen allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" loading="lazy"/> : <div className="player-status">{player?.spotify.status === "not_found" ? "NOT FOUND ON SPOTIFY" : player?.spotify.status === "needs_review" ? "SPOTIFY MATCH NEEDS REVIEW" : player ? "SPOTIFY MATCH PENDING" : "PLAYER READY"}</div>}</div>
  </main>;
}
