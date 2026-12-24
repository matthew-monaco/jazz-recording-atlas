#!/usr/bin/env python3
"""Run preflight and the album-first MusicBrainz ingestion from a staged manifest."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def pipeline_arguments(root: Path) -> tuple[list[str], list[str], str]:
    manifest_path = root / "download-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"snapshot download manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inputs = manifest.get("pipeline_inputs") or {}
    required = ("canonical_metadata", "canonical_release_map", "canonical_recording_map", "release_jsonl")
    missing = [key for key in required if not inputs.get(key)]
    entity_inputs = inputs.get("entity_inputs") or {}
    required_entities = ("release-group", "artist", "recording", "work", "instrument")
    missing_entities = [key for key in required_entities if not entity_inputs.get(key)]
    if missing or missing_entities:
        raise ValueError(f"download manifest missing pipeline inputs: {missing}; entity inputs: {missing_entities}")
    paths = [Path(inputs[key]) for key in required]
    paths.extend(Path(entity_inputs[key]) for key in required_entities)
    absent = [str(path) for path in paths if not path.is_file()]
    if absent:
        raise FileNotFoundError(f"staged pipeline inputs are missing: {absent}")
    label = f"json-{manifest['json_snapshot']}+canonical-{manifest['canonical_snapshot']}"
    common = [
        "--canonical-metadata", inputs["canonical_metadata"],
        "--canonical-release-map", inputs["canonical_release_map"],
        "--canonical-recording-map", inputs["canonical_recording_map"],
        "--release-jsonl", inputs["release_jsonl"],
    ]
    for kind in required_entities:
        common.extend(["--entity-input", f"{kind}={entity_inputs[kind]}"])
    preflight = common + ["--snapshot-label", label, "--report", str(root / "preflight-report.json")]
    ingestion = common + [
        "--snapshot-label", label,
        "--preflight-report", str(root / "preflight-report.json"),
        "--work-dir", str(root / "work"),
    ]
    return preflight, ingestion, label


def run(root: Path) -> dict:
    root = root.resolve()
    preflight_args, ingestion_args, label = pipeline_arguments(root)
    repository_root = Path(__file__).resolve().parents[1]
    subprocess.run(
        [sys.executable, str(repository_root / "scripts/validate_musicbrainz_dump_inputs.py"), *preflight_args],
        check=True,
    )
    subprocess.run(
        [sys.executable, str(repository_root / "scripts/run_musicbrainz_dump_ingestion.py"), *ingestion_args],
        check=True,
    )
    ingestion_manifest = root / "work" / "ingestion-manifest.json"
    manifest = json.loads(ingestion_manifest.read_text(encoding="utf-8"))
    summary = {
        "status": "completed_review_build",
        "snapshot_label": label,
        "preflight_report": str(root / "preflight-report.json"),
        "ingestion_manifest": str(ingestion_manifest),
        "final_album_review_file": manifest["final_album_review_file"],
        "release_level_review_file": manifest["release_level_review_file"],
        "release_count": manifest["releases"]["release_entities_processed"],
        "entity_count": manifest["entities"]["entity_count"],
        "tracks_enriched": manifest["enrichment"]["tracks_enriched"],
        "tracks_with_work_candidates": manifest["enrichment"]["tracks_with_work_candidates"],
        "tracks_with_direct_personnel_relationships": manifest["enrichment"]["tracks_with_direct_personnel_relationships"],
        "track_instrument_attribute_matches": manifest["enrichment"]["instrument_attribute_matches"],
        "album_family_count": manifest["album_families"].get("album_families"),
        "tracklist_audit": manifest["tracklist_audit"],
        "publication": "not_published_human_verification_required",
    }
    summary_path = root / "run-summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Root used by download_musicbrainz_snapshots.py")
    args = parser.parse_args()
    run(args.root)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
