#!/usr/bin/env python3
"""Build the unresolved species-image report and owner-facing asset packet."""
import argparse
import json
from collections import Counter
from pathlib import Path

from check_species_images import audit as audit_species_images

ROOT = Path(__file__).resolve().parent.parent
MEDIA_DIR = ROOT / "data/media"
DATE = "2026-11-27"
PACKS = ("bird-vn", "butterfly-vn", "bird-th", "butterfly-th")
UNRESOLVED = MEDIA_DIR / f"unresolved-species-images-{DATE}.json"
PACKET = MEDIA_DIR / f"remaining-species-assets-owner-packet-{DATE}.md"

TAXONOMY_TOKENS = (
    "ambiguous-shared-image",
    "rank-changing-synonym-rejected",
    "uncertain-different-epithet-synonym-rejected",
    "accepted-taxon-collision-rejected",
    "gbif-target-collision-rejected",
)
GROUPS = {
    "taxonomic-ambiguity": "Taxonomic ambiguity — expert review first",
    "licence-attribution": "Licence or attribution barrier — rights/permission first",
    "missing-usable-source": "Missing usable exact source — replacement photo first",
}
ACTIONS = {
    "taxonomic-ambiguity": "Confirm the accepted taxon/name mapping before using any image; then supply or select an exact-name openly licensed photo.",
    "licence-attribution": "Obtain the photographer/rights-holder permission or replace with a photo explicitly licensed CC0, CC BY, or CC BY-SA with credit metadata.",
    "missing-usable-source": "Supply or commission a species-confirmed photo with an open licence; no exact usable open source was found by the automated sources.",
}


def read_jsonl(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {json.loads(line)["sciName"]: json.loads(line) for line in path.read_text().splitlines() if line.strip()}


def evidence() -> dict[str, dict[str, dict]]:
    return {
        "commons": read_jsonl(MEDIA_DIR / f"commons-species-images-{DATE}.jsonl"),
        "category": read_jsonl(MEDIA_DIR / f"commons-category-species-images-{DATE}.jsonl"),
        "inat": read_jsonl(MEDIA_DIR / f"inat-species-images-{DATE}.jsonl"),
        "synonym": read_jsonl(MEDIA_DIR / f"inat-synonym-species-images-{DATE}.jsonl"),
        "gbif": read_jsonl(MEDIA_DIR / f"gbif-species-images-{DATE}.jsonl"),
    }


def all_pack_rows() -> dict[str, list[dict]]:
    return {
        pack: [json.loads(line) for line in (ROOT / "public/packs" / pack / "species.ndjson").read_text().splitlines() if line.strip()]
        for pack in PACKS
    }


def has_species_image(row: dict) -> bool:
    return any(
        "archetype" not in image.get("thumbUrl", "") and "placeholder" not in image.get("thumbUrl", "")
        for image in row.get("images") or []
    )


def unresolved_rows(rows_by_pack: dict[str, list[dict]]) -> list[dict]:
    rows = []
    for pack in PACKS:
        for row in rows_by_pack[pack]:
            plate = (row.get("provenance") or {}).get("plate") or {}
            if plate.get("placeholder") or not has_species_image(row):
                rows.append({
                    "pack": pack,
                    "id": row.get("id"),
                    "sciName": row.get("sciName"),
                    "family": row.get("family"),
                    "withheldReason": plate.get("withheldReason") or "unrecorded",
                })
    return rows


def provisional_rows(rows_by_pack: dict[str, list[dict]]) -> list[dict]:
    rows = []
    for pack in PACKS:
        for row in rows_by_pack[pack]:
            plate = (row.get("provenance") or {}).get("plate") or {}
            review = plate.get("taxonomyReview") or {}
            if review.get("manualReviewRequired") is True:
                rows.append({
                    "pack": pack,
                    "id": row.get("id"),
                    "sciName": row.get("sciName"),
                    "queryName": review.get("queryName"),
                    "acceptedScientificName": review.get("acceptedScientificName"),
                    "equivalenceClass": review.get("equivalenceClass") or "",
                    "synonymEvidenceCount": review.get("synonymEvidenceCount"),
                    "independentDatasetCount": review.get("independentDatasetCount"),
                })
    return rows


def classify_gap(name: str, reason: str, ev: dict[str, dict[str, dict]]) -> str:
    if any(token in reason for token in TAXONOMY_TOKENS):
        return "taxonomic-ambiguity"
    category_rejections = (ev["category"].get(name) or {}).get("rejections") or {}
    if category_rejections.get("multi-taxon-categories") or category_rejections.get("conflicting-taxon-title"):
        return "taxonomic-ambiguity"
    if category_rejections.get("license-rejected") or category_rejections.get("attribution-rejected"):
        return "licence-attribution"
    gbif_counts = (ev["gbif"].get(name) or {}).get("rejectionCounts") or {}
    if gbif_counts.get("no-open-media-license") or gbif_counts.get("attribution-rejected"):
        return "licence-attribution"
    for source in ("commons", "inat", "synonym"):
        status = (ev[source].get(name) or {}).get("status", "")
        if status in {"license-rejected", "attribution-rejected"}:
            return "licence-attribution"
    return "missing-usable-source"


def compact_counts(counts: dict | None) -> str:
    if not counts:
        return ""
    return ", ".join(f"{key}×{value}" for key, value in sorted(counts.items()))


def evidence_summary(name: str, ev: dict[str, dict[str, dict]]) -> str:
    parts = []
    commons = ev["commons"].get(name) or {}
    if commons.get("status"):
        parts.append("Wikidata/P18: " + commons["status"])
    category = ev["category"].get(name) or {}
    if category.get("status"):
        detail = compact_counts(category.get("rejections"))
        parts.append("Commons category: " + category["status"] + (f" ({detail})" if detail else ""))
    inat = ev["inat"].get(name) or {}
    if inat.get("status"):
        candidates = ",".join((inat.get("candidateTaxonNames") or [])[:3])
        parts.append("iNaturalist: " + inat["status"] + (f" (candidate taxa: {candidates})" if candidates else ""))
    synonym = ev["synonym"].get(name) or {}
    if synonym.get("status") and synonym.get("status") != "no-usable-exact-synonym":
        parts.append("synonym route: " + synonym["status"])
    gbif = ev["gbif"].get(name) or {}
    if gbif.get("status"):
        detail = compact_counts(gbif.get("rejectionCounts"))
        occurrence_count = gbif.get("occurrencesWithMedia")
        occurrence_text = f", {occurrence_count} media occurrences" if occurrence_count is not None else ""
        parts.append("GBIF: " + gbif["status"] + occurrence_text + (f" ({detail})" if detail else ""))
    return "; ".join(parts)


def write_unresolved_report(rows: list[dict], path: Path) -> None:
    by_pack: dict[str, dict] = {}
    for pack in PACKS:
        pack_rows = [row for row in rows if row["pack"] == pack]
        total = sum(1 for line in (ROOT / "public/packs" / pack / "species.ndjson").read_text().splitlines() if line.strip())
        by_pack[pack] = {
            "species": total,
            "unresolvedRows": len(pack_rows),
            "unresolvedUniqueNames": len({row["sciName"] for row in pack_rows}),
        }
    doc = {
        "generated": DATE,
        "definition": "Rows still using archetype placeholders after exact Commons Wikidata/category, direct iNaturalist, GBIF occurrence-media, and review-flagged synonym searches. Staged candidates are not live.",
        "totals": {
            "unresolvedRows": len(rows),
            "unresolvedUniqueScientificNames": len({row["sciName"] for row in rows}),
        },
        "packs": by_pack,
        "reasonCounts": dict(Counter(row["withheldReason"] for row in rows).most_common()),
        "rows": rows,
    }
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def markdown_table(headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(value or "").replace("|", "\\|") for value in row) + " |")
    return lines


def coverage_snapshot() -> dict:
    report, errors = audit_species_images()
    manifest = json.loads((MEDIA_DIR / "pack-media-release.json").read_text())
    return {
        "species": sum(pack["species"] for pack in report.values()),
        "candidate": sum(pack["speciesSpecificCandidates"] for pack in report.values()),
        "verified": sum(pack["verifiedSourceImages"] for pack in report.values()),
        "provisional": sum(pack["provisionalSourceImages"] for pack in report.values()),
        "stagedObjects": manifest.get("objectCount"),
        "stagedBytes": manifest.get("totalBytes"),
        "gateErrors": len(errors),
    }


def write_owner_packet(rows: list[dict], provisional: list[dict], ev: dict[str, dict[str, dict]], path: Path) -> None:
    grouped = {key: [] for key in GROUPS}
    for row in rows:
        grouped[classify_gap(row["sciName"], row["withheldReason"], ev)].append(row)
    counts = Counter(row["pack"] for row in rows)
    coverage = coverage_snapshot()
    lines = [
        "# Remaining species-image assets and permissions packet (2026-11-27)",
        "",
        "Local triage packet only: no one has been contacted, no production upload has occurred, and nothing here is a legal or expert taxonomic determination.",
        "",
        "## Coverage snapshot",
        "",
        f"- Strict exact-name verified candidates: **{coverage['verified']}/{coverage['species']} rows**.",
        f"- Provisional synonym-mediated candidates: **{coverage['provisional']} rows**; these remain `manualReviewRequired` and must not be presented as expert-verified.",
        f"- Total candidate/staged coverage: **{coverage['candidate']}/{coverage['species']} rows**; staged hosted objects documented locally: **{coverage['stagedObjects']}** ({coverage['stagedBytes']} bytes).",
        "- Live production coverage from this branch: **0** until the approved R2 upload and media-route probe complete.",
        f"- Remaining placeholder rows: **{len(rows)}** across {len({row['sciName'] for row in rows})} unique scientific names (" + ", ".join(f"{pack} {counts[pack]}" for pack in PACKS) + ").",
        "",
        "## Provisional accepted images requiring expert taxonomic confirmation",
        "",
        "These images already pass machine rights/source checks, but the species identity reaches the pack name only through a recorded synonym. Confirm or reject each mapping before calling the rows verified.",
        "",
    ]
    lines += markdown_table(
        ["Pack", "Row", "Pack scientific name", "Queried/accepted name", "Equivalence", "Evidence counts"],
        [[row["pack"], row["id"], row["sciName"], row["queryName"], row["equivalenceClass"], f"synonyms {row['synonymEvidenceCount']}; independent datasets {row['independentDatasetCount']}"] for row in provisional],
    )
    lines += ["", "## Remaining assets by primary blocker", ""]
    for group, title in GROUPS.items():
        group_rows = sorted(grouped[group], key=lambda row: (row["pack"], row["sciName"]))
        lines += [
            f"### {title} ({len(group_rows)} rows)",
            "",
            ACTIONS[group],
            "",
        ]
        lines += markdown_table(
            ["Pack", "Row", "Scientific name", "Family", "Evidence summary"],
            [[row["pack"], row["id"], row["sciName"], row["family"], evidence_summary(row["sciName"], ev)] for row in group_rows],
        )
        lines.append("")
    lines += [
        "## Permission checklist for owners or expert photographers",
        "",
        "For each contributed image, collect all of the following before it enters the pipeline:",
        "",
        "1. Species confirmation: the photographer or expert states the exact scientific name, and a taxonomist confirms any synonym, split, lump, or subspecies mismatch listed above.",
        "2. Rights authority: the contributor is the photographer/rights holder or has written permission from that person or institution.",
        "3. Licence: explicit CC0, CC BY, or CC BY-SA at the image level. CC BY is preferred when attribution is practical; NC, ND, all-rights-reserved, dataset-level-only, or unstated licences are not usable.",
        "4. Attribution text: exact creator credit, source page URL, licence name/version and licence URL.",
        "5. Image suitability: one identifiable organism, sharp enough for field comparison, at least 240×160 px, not a map, sonogram, multi-species plate, or image whose title/metadata names a conflicting species.",
        "6. Provenance: original file or stable source URL plus date/place/institution/occurrence or observation identifier where available.",
        "7. Licence consistency: if the source is CC BY-SA, the distributed derivative must remain CC BY-SA; if the image is a museum/specimen record, verify the media object licence rather than relying on the dataset licence.",
        "",
        "Send only the image file or stable URL plus the checklist answers. Do not upload or publish anything until the coordinator/owner approves the release lane.",
    ]
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unresolved", default=str(UNRESOLVED))
    parser.add_argument("--packet", default=str(PACKET))
    args = parser.parse_args()
    rows_by_pack = all_pack_rows()
    rows = unresolved_rows(rows_by_pack)
    unresolved_path = Path(args.unresolved)
    packet_path = Path(args.packet)
    write_unresolved_report(rows, unresolved_path)
    write_owner_packet(rows, provisional_rows(rows_by_pack), evidence(), packet_path)
    print(f"unresolved rows: {len(rows)}; unique names: {len({row['sciName'] for row in rows})}")
    print(f"wrote {unresolved_path.relative_to(ROOT)} and {packet_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
