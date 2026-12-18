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
  discNumber: number; trackNumber: number; trackTitle: string; durationSeconds: number | null;
};
export type Recording = {
  id: string; title: string; durationSeconds: number | null;
  recordingDate: DateEvidence; earliestReleaseDate: DateEvidence;
  groupName?: string | null; artistCredits?: ArtistCredit[]; label?: string | null;
  releaseAppearances?: ReleaseAppearance[]; credits: Credit[];
  works?: MusicalWork[];
  spotify: { status: "matched" | "not_found" | "pending"; trackId?: string | null; url?: string | null };
  genres: string[]; provenance: string[]; reviewStatus: "verified" | "needs_review" | "candidate";
};