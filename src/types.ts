// Shared frontend contract for recording dates, source evidence, credits, release appearances, and works.
// Keep these types aligned with the objects emitted by scripts/export_site.py.
export type DatePrecision = "year" | "month" | "day" | "unknown";
export type DateEvidence = { value: string | null; precision: DatePrecision; confidence: "high" | "medium" | "low" | "unknown"; note?: string };
export type CreditRole = "performer" | "leader" | "composer" | "lyricist" | "arranger" | "conductor" | "producer" | "engineer" | "other";
export type CreditEvidence = { source: string; url?: string | null; locator?: string | null; confidence: "high" | "medium" | "low" | "unknown"; status: "accepted" | "candidate" | "rejected" | "disputed"; notes?: string | null };
export type Credit = {
  personId: string;
  name: string;
  aliases: string[];
  lifeDates?: string;
  instruments: string[];
  creditType: CreditRole;
  sourceStatus: "verified" | "candidate" | "disputed";
  sourceEvidence?: CreditEvidence[];
};
export type WorkCredit = {
  personId: string;
  name: string;
  aliases: string[];
  lifeDates?: string;
  role: "composer" | "lyricist" | "arranger" | "librettist" | "translator" | "other";
  sourceStatus: "verified" | "candidate" | "disputed";
};
export type MusicalWork = { id: string; title: string; credits: WorkCredit[] };
export type ArtistCredit = { name: string; entityType: "person" | "group" | "unknown"; personId?: string | null; groupId?: string | null; sourceStatus: "verified" | "candidate" | "disputed" };
export type ReleaseAppearance = {
  releaseId: string; title: string; date: string | null; datePrecision: DatePrecision;
  label?: string | null; catalogNumber?: string | null; format?: string | null; country?: string | null;
  artistCredits?: ArtistCredit[];
  fieldEvidence?: { field: string; value: string; source: string; url?: string | null; locator?: string | null; confidence: string; status: string; notes?: string | null }[];
  labels?: { name: string; catalogNumber?: string | null; discogsLabelId?: string | null; source?: string | null }[];
  identifiers?: { type: string; value: string; description?: string | null; source?: string | null }[];
  genres?: string[]; styles?: string[];
  releaseFamilyId?: string | null; releaseFamilyTitle?: string | null;
  releaseFamilyOriginalReleaseId?: string | null;
  releaseFamilyStatus?: "verified" | "candidate" | "disputed" | null;
  releaseFamilyMemberStatus?: "verified" | "candidate" | "disputed" | null;
  releaseFamilyEditionType?: "original" | "reissue" | "remaster" | "expanded" | "anniversary" | "compilation" | "other" | null;
  releaseFamilySource?: string | null; releaseFamilySourceUrl?: string | null;
  releaseFamilySourceLocator?: string | null;
  discNumber: number; trackNumber: number; trackTitle: string; durationSeconds: number | null;
};

export type WikipediaEvidence = {
  source: { pageTitle: string; pageId: number; revisionId: number; revisionTimestamp?: string | null; retrievedAt?: string; url: string; license: string };
  releaseContext: {
    releaseTitle: string; albumTitle: string; artist?: string | null; released?: string | null;
    recordedPeriod?: string | null; studio?: string | null; venue?: string | null;
    genre?: string | null; label?: string | null; producer?: string | null;
    fields: Record<string, string>; citations: Record<string, string[]>; matchStatus: "candidate" | "needs_review" | "unmatched";
  };
  trackContext: {
    trackNumber?: number | null; tracklistIndex: number; tracklistTemplate?: string | null; templateIndex?: number | null;
    title: string; releaseTrackLength?: string | null; releaseTrackDurationMs?: number | null;
    writerText?: string | null; lyricistText?: string | null; composerText?: string | null; arrangerText?: string | null;
    extra?: string | null; note?: string | null; citations: string[];
    matchStatus: "candidate" | "needs_review" | "unmatched" | "ambiguous"; matchRationale: string;
  };
  scopeNotes: string[];
};

export type SessionPersonnelEntry = { personId?: string | null; name: string; instrument: string; applicability?: string | null; appliesToTrack?: boolean; sourceStatus: "verified" | "candidate" | "disputed" };
export type SessionEvidence = {
  sessionId: string;
  personnelEntries?: SessionPersonnelEntry[]; date: string | null; datePrecision: DatePrecision; location: string | null; venue: string | null;
  label: string | null; leader: string | null; personnelRoster: string | null;
  sessionNotes: (string | { recordedText?: string | null; studio?: string | null; producer?: string | null })[];
  reportMetadata: Record<string, unknown>; source: string; sourceUrl: string | null; sourceLocator: string | null;
  trackTitle: string; trackPosition: string | null; trackLocator: string | null; matrixText: string | null;
  issueReferences: string[]; sourceDurationSeconds: number | null; composerText: string | null; performanceNotes: string[];
  confidence: "high" | "medium" | "low" | "unknown"; reviewStatus: string; matchStatus: string; matchRationale: string;
};

export type Recording = {
  id: string; title: string; durationSeconds: number | null;
  recordingDate: DateEvidence; earliestReleaseDate: DateEvidence;
  groupName?: string | null; artistCredits?: ArtistCredit[]; label?: string | null;
  releaseAppearances?: ReleaseAppearance[]; sessionEvidence?: SessionEvidence[]; wikipediaEvidence?: WikipediaEvidence[]; credits: Credit[];
  works?: MusicalWork[];
  spotify: { status: "matched" | "not_found" | "pending" | "needs_review"; trackId?: string | null; url?: string | null };
  genres: string[]; provenance: string[]; reviewStatus: "verified" | "needs_review" | "candidate";
};