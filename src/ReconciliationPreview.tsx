import preview from "./reconciliation-preview.json";

type Member = {
  id: string;
  title: string;
  artist: string;
  durationMs: number | null;
  recordingDate: string;
  earliestReleaseYear: string;
  artistCredits: string[];
  releaseAppearanceCount: number;
};
type SharedAppearance = {
  releaseId: string;
  title: string;
  date: string;
  leftPosition?: string | null;
  rightPosition?: string | null;
};
type Pair = {
  id: string;
  title: string;
  classification: string;
  confidence: string;
  mergeEligible: boolean;
  durationDifferenceSeconds: number | null;
  titleSimilarity?: number | null;
  artistSimilarity?: number | null;
  sharedArtists: string[];
  evidence: string[];
  sharedReleaseCount: number;
  sameTrackPositionCount: number;
  members: Member[];
  sharedAppearances: SharedAppearance[];
};
type Preview = {
  catalogGeneratedAt: string;
  scope: { albums: number; recordings: number; source: string };
  candidatePairCount: number;
  candidateRecordingCount: number;
  automaticMergesPerformed: number;
  policy: string;
  limitations: string;
  pairs: Pair[];
};

const data = preview as Preview;
const duration = (ms: number | null) => {
  if (!ms) return "duration unknown";
  const seconds = Math.round(ms / 1000);
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
};
const evidenceLabel: Record<string, string> = {
  normalized_title: "Normalized track title agrees",
  shared_artist_credit: "Artist credit agrees",
  close_duration: "Duration within 3 seconds",
  shared_musicbrainz_recording_identifier: "Shared MusicBrainz recording identifier",
  shared_isrc_identifier: "Shared ISRC",
  same_release_ids: "Both records point to the same release IDs",
  same_release_track_position: "Same release track position",
  fuzzy_title_similarity: "Similar track titles",
  artist_name_similarity: "Similar artist credits",
};

export default function ReconciliationPreview() {
  return (
    <section className="recon-preview" id="reconciliation-preview" aria-labelledby="recon-title">
      <details open>
        <summary>
          <span className="recon-kicker">IDENTITY RESOLUTION · EARLY DATA PREVIEW</span>
          <strong id="recon-title">Duplicate candidates to inspect</strong>
          <span className="recon-summary-count">{data.candidatePairCount} candidate pair · {data.automaticMergesPerformed} merges made</span>
        </summary>
        <div className="recon-body">
          <div className="recon-stats">
            <div><strong>{data.scope.albums}</strong><span>rebuild albums</span></div>
            <div><strong>{data.scope.recordings}</strong><span>recordings scanned</span></div>
            <div><strong>{data.candidatePairCount}</strong><span>candidate pairs</span></div>
            <div><strong>{data.automaticMergesPerformed}</strong><span>automatic merges</span></div>
          </div>
          <p className="recon-note">{data.limitations} Snapshot: {data.catalogGeneratedAt?.slice(0, 10) || "date not recorded"}.</p>
          {data.pairs.length ? data.pairs.map((pair) => (
            <article className="recon-pair" key={pair.id}>
              <div className="recon-pair-heading">
                <div>
                  <span className="recon-status">{pair.confidence}</span>
                  <h3>{pair.title}</h3>
                </div>
                <span className="recon-no-merge">Review only · no merge</span>
              </div>
              <div className="recon-members">
                {pair.members.map((member) => (
                  <div className="recon-member" key={member.id}>
                    <strong>{member.title}</strong>
                    <span>{member.artist} · {duration(member.durationMs)}</span>
                    <span>First known release: {member.earliestReleaseYear}</span>
                    <span>{member.releaseAppearanceCount} release appearances</span>
                    <code>{member.id}</code>
                  </div>
                ))}
              </div>
              <div className="recon-evidence">
                <strong>Why these were paired</strong>
                <ul>
                  {pair.evidence.map((item) => <li key={item}>{evidenceLabel[item] || item.replace(/_/g, " ")}</li>)}
                  {pair.durationDifferenceSeconds !== null && <li>Duration difference: {pair.durationDifferenceSeconds} seconds</li>}
                  {pair.sharedReleaseCount > 0 && <li>{pair.sharedReleaseCount} overlapping release appearances</li>}
                  {pair.sameTrackPositionCount > 0 && <li>{pair.sameTrackPositionCount} matching track positions within those releases</li>}
                </ul>
              </div>
              {pair.sharedAppearances.length > 0 && (
                <details className="recon-appearances">
                  <summary>Inspect overlapping releases ({pair.sharedAppearances.length})</summary>
                  <ul>
                    {pair.sharedAppearances.map((appearance) => (
                      <li key={appearance.releaseId}>
                        <span>{appearance.title}</span>
                        <span>{appearance.date}</span>
                        <code>{appearance.releaseId.slice(0, 8)}</code>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              <p className="recon-caution">A repeated release appearance is strong corroboration, but the system does not collapse the two IDs. Take/version evidence and source claims still need review.</p>
            </article>
          )) : <p className="recon-empty">No candidate pairs were produced from this snapshot. That is not evidence that the underlying archive contains no duplicates.</p>}
          <p className="recon-policy">{data.policy}</p>
        </div>
      </details>
    </section>
  );
}
