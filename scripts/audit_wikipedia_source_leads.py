#!/usr/bin/env python3
"""Summarize citation source families and domains from Wikipedia research JSONL."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.discover_wikipedia_sources import classify_url, urls_in


def domain_for(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def build_inventory(records: list[dict]) -> dict:
    category_counts: Counter[str] = Counter()
    domains: dict[str, dict] = {}
    page_summaries = []
    total_citations = 0
    total_external_links = 0

    def domain_entry(host: str) -> dict:
        if host not in domains:
            domains[host] = {
                "domain": host,
                "citationUrlCount": 0,
                "externalLinkCount": 0,
                "pageTitles": set(),
                "sourceCategories": set(),
                "sampleUrls": [],
                "sampleCitationTexts": [],
            }
        return domains[host]

    for record in records:
        if record.get("error"):
            page_summaries.append({
                "pageTitle": record.get("page_title"),
                "status": "source_unavailable",
                "error": record["error"],
            })
            continue

        page_title = record.get("page_title") or "(untitled)"
        citations = record.get("citations") or []
        if not citations:
            # The album metadata collector stores references by article section,
            # rather than in the flat "citations" shape emitted by the separate
            # source-discovery collector. Normalize both formats here.
            section_citations = record.get("section_citations") or {}
            normalized = []
            if isinstance(section_citations, dict):
                for section, entries in section_citations.items():
                    for raw in entries or []:
                        if isinstance(raw, dict):
                            citation = dict(raw)
                            citation.setdefault("section", section)
                            normalized.append(citation)
                        else:
                            text = str(raw)
                            urls = urls_in(text)
                            normalized.append({
                                "section": section,
                                "display_text": text,
                                "urls": urls,
                                "source_categories": sorted({classify_url(url) for url in urls}),
                            })
            citations = normalized
        external_links = record.get("external_links") or []
        total_citations += len(citations)
        total_external_links += len(external_links)
        page_citation_domains = set()
        page_external_domains = set()

        for citation in citations:
            categories = citation.get("source_categories") or (
                ["unclassified"] if citation.get("urls") else ["no_external_url"]
            )
            for category in categories:
                category_counts[category] += 1
            citation_text = citation.get("display_text") or ""
            for url in citation.get("urls") or []:
                host = domain_for(url)
                if not host:
                    continue
                entry = domain_entry(host)
                entry["citationUrlCount"] += 1
                entry["pageTitles"].add(page_title)
                entry["sourceCategories"].update(categories)
                page_citation_domains.add(host)
                if len(entry["sampleUrls"]) < 5 and url not in entry["sampleUrls"]:
                    entry["sampleUrls"].append(url)
                if citation_text and len(entry["sampleCitationTexts"]) < 5 and citation_text not in entry["sampleCitationTexts"]:
                    entry["sampleCitationTexts"].append(citation_text[:500])

        for link in external_links:
            url = link.get("url") or ""
            host = domain_for(url)
            if not host:
                continue
            entry = domain_entry(host)
            entry["externalLinkCount"] += 1
            entry["pageTitles"].add(page_title)
            category = link.get("source_category") or "unclassified"
            entry["sourceCategories"].add(category)
            page_external_domains.add(host)
            if len(entry["sampleUrls"]) < 5 and url not in entry["sampleUrls"]:
                entry["sampleUrls"].append(url)

        page_summaries.append({
            "pageTitle": page_title,
            "pageId": record.get("page_id"),
            "revisionId": record.get("revision_id"),
            "citationCount": len(citations),
            "externalLinkCount": len(external_links),
            "citationDomains": sorted(page_citation_domains),
            "externalLinkDomains": sorted(page_external_domains),
            "status": "retrieved",
        })

    domain_rows = []
    for host, entry in domains.items():
        domain_rows.append({
            **entry,
            "pageTitles": sorted(entry["pageTitles"]),
            "pageCount": len(entry["pageTitles"]),
            "sourceCategories": sorted(entry["sourceCategories"]),
        })
    domain_rows.sort(
        key=lambda item: (item["citationUrlCount"], item["externalLinkCount"], item["pageCount"], item["domain"]),
        reverse=True,
    )
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "pagesProcessed": len(records),
        "pagesRetrieved": sum(1 for item in page_summaries if item["status"] == "retrieved"),
        "pagesUnavailable": sum(1 for item in page_summaries if item["status"] != "retrieved"),
        "totalCitations": total_citations,
        "totalExternalLinks": total_external_links,
        "uniqueDomains": len(domain_rows),
        "citationSourceCategoryCounts": dict(category_counts.most_common()),
        "topDomains": domain_rows[:50],
        "domains": domain_rows,
        "pages": page_summaries,
        "interpretation": [
            "Citation and external-link frequency is a discovery signal, not a quality score.",
            "Archived URLs may be mirrors of another publisher; identify and evaluate the original source.",
            "A source family is useful only for fields it actually documents; chart/review sources do not establish session personnel.",
            "Follow citations to original liner notes, session logs, label catalogues, specialist discographies, and institutional records where possible.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="artifacts/wikipedia-source-leads.jsonl")
    parser.add_argument("--output", default="artifacts/wikipedia-source-inventory.json")
    args = parser.parse_args()
    records = [
        json.loads(line)
        for line in Path(args.input).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    report = build_inventory(records)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wikipedia source inventory: {report['pagesRetrieved']} pages, "
        f"{report['totalCitations']} citations, {report['uniqueDomains']} domains."
    )


if __name__ == "__main__":
    main()
