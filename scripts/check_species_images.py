#!/usr/bin/env python3
"""Coverage and rights gate for published pack species images.

This is not a biological identification review. It enforces the machine-checkable
contract that a non-placeholder image is species-specific, exactly sourced,
attributed, licensed for redistribution/derivatives, and not a reused generic
archetype. It exits nonzero when any displayed non-archetype image has missing
or unacceptable rights evidence; coverage is printed either way.
"""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ("bird-vn", "butterfly-vn", "bird-th", "butterfly-th")
OPEN_REFERENCE_LICENSES = {"cc0", "pd", "cc-by", "cc-by-sa"}
COMMONS_MODEL = "wikimedia-commons-image"
INAT_MODEL = "inaturalist-photo"
COMMONS_CATEGORY_MODEL = "wikimedia-commons-category-image"
GBIF_MODEL = "gbif-occurrence-media"
INAT_SYNONYM_MATCH = "synonym-mediated exact scientific name; research-grade iNaturalist observation"
GBIF_SYNONYM_MATCH = "synonym-mediated exact GBIF species concept; occurrence-level open media licence"
SOURCE_MODEL_MATCHES = {
    COMMONS_MODEL: "exact scientific name via Wikidata P225; curated P18 image",
    INAT_MODEL: "exact scientific name; research-grade iNaturalist observation",
    COMMONS_CATEGORY_MODEL: "exact scientific-name Wikimedia Commons category; direct category member",
    GBIF_MODEL: "exact GBIF species concept; occurrence-level open media licence",
}


def rows_for(pack: str) -> list[dict]:
    return [json.loads(line) for line in (ROOT / "public/packs" / pack / "species.ndjson").read_text().splitlines() if line.strip()]


def audit(verify_local_media: bool = False) -> tuple[dict, list[str]]:
    report = {}
    errors: list[str] = []
    commons_by_species = {}
    image_species = defaultdict(set)
    for pack in PACKS:
        rows = rows_for(pack)
        stats = Counter()
        licenses = Counter()
        reasons = Counter()
        for row in rows:
            name = row.get("sciName", row.get("id", "unknown"))
            plate = (row.get("provenance") or {}).get("plate") or {}
            images = row.get("images") or []
            non_archetype = [im for im in images if "archetype" not in im.get("thumbUrl", "") and "placeholder" not in im.get("thumbUrl", "")]
            if plate.get("placeholder") or not non_archetype:
                stats["placeholder_or_archetype"] += 1
                withheld = str(plate.get("withheldReason") or plate.get("model") or "unrecorded")
                reasons[withheld] += 1
                if plate.get("placeholder"):
                    if plate.get("imageSha256") or plate.get("sourceSha256") or plate.get("referenceAuthor"):
                        errors.append(f"{pack}/{name}: placeholder carries stale accepted-image provenance")
                    if withheld.lower() in OPEN_REFERENCE_LICENSES:
                        errors.append(f"{pack}/{name}: placeholder withheld reason is a licence, not an acquisition failure")
                continue
            stats["species_specific_candidate"] += 1
            model = plate.get("model")
            ref = (plate.get("referenceLicense") or "").lower()
            licenses[ref or "unrecorded"] += 1
            if ref not in OPEN_REFERENCE_LICENSES:
                errors.append(f"{pack}/{name}: displayed species image has unacceptable or unrecorded reference licence {ref or 'unrecorded'}")
            for im in non_archetype:
                if "-NC" in im.get("license", "").upper() or "-ND" in im.get("license", "").upper():
                    errors.append(f"{pack}/{name}: displayed image licence is NC/ND")
                if not im.get("credit") or not im.get("license"):
                    errors.append(f"{pack}/{name}: displayed image lacks credit/licence")
                if verify_local_media and model in SOURCE_MODEL_MATCHES:
                    media_path = ROOT / "public/packs" / pack / im.get("thumbUrl", "")
                    if not media_path.exists():
                        errors.append(f"{pack}/{name}: verified image file missing locally")
                    elif plate.get("imageSha256") and hashlib.sha256(media_path.read_bytes()).hexdigest() != plate.get("imageSha256"):
                        errors.append(f"{pack}/{name}: verified image file hash does not match provenance")
            if model in SOURCE_MODEL_MATCHES:
                stats[f"model:{model}"] += 1
                commons_by_species[(pack, name)] = plate.get("imageSha256")
                expected = SOURCE_MODEL_MATCHES[model]
                valid_matches = {expected}
                if model == INAT_MODEL:
                    valid_matches.add(INAT_SYNONYM_MATCH)
                if model == GBIF_MODEL:
                    valid_matches.add(GBIF_SYNONYM_MATCH)
                if plate.get("match") not in valid_matches:
                    errors.append(f"{pack}/{name}: source image lacks exact-name identity evidence")
                if plate.get("match") in {INAT_SYNONYM_MATCH, GBIF_SYNONYM_MATCH}:
                    review = plate.get("taxonomyReview") or {}
                    if review.get("originalName") != name or not review.get("queryName") or not review.get("acceptedUsageKey") or review.get("manualReviewRequired") is not True:
                        errors.append(f"{pack}/{name}: synonym-mediated image lacks complete source-taxonomy review evidence")
                    stats["synonym_review_candidate"] += 1
                else:
                    if plate.get("taxonomyReview"):
                        errors.append(f"{pack}/{name}: exact-name image carries unexpected synonym-review provenance")
                    stats["verified_source_image"] += 1
                if not plate.get("referencePhotoUrl") or not plate.get("referenceAuthor"):
                    errors.append(f"{pack}/{name}: source image lacks source page or author")
                if not plate.get("imageSha256"):
                    errors.append(f"{pack}/{name}: source image lacks sha256")
                if ref in {"cc-by", "cc-by-sa"} and not plate.get("referenceLicenseUrl"):
                    errors.append(f"{pack}/{name}: source image lacks licence URL")
                for im in non_archetype:
                    if not im.get("sourceUrl"):
                        errors.append(f"{pack}/{name}: image object lacks sourceUrl")
                    if ref in {"cc-by", "cc-by-sa"} and not im.get("licenseUrl"):
                        errors.append(f"{pack}/{name}: image object lacks licenseUrl")
                    if plate.get("imageSha256"):
                        image_species[plate["imageSha256"]].add(name)
            elif ref in OPEN_REFERENCE_LICENSES:
                stats["legacy_open_reference"] += 1
                if not plate.get("referencePhotoUrl"):
                    errors.append(f"{pack}/{name}: legacy open image lacks reference source URL")
            else:
                stats["rights_rejected"] += 1
        report[pack] = {
            "species": len(rows),
            "speciesSpecificCandidates": stats["species_specific_candidate"],
            "verifiedSourceImages": stats["verified_source_image"],
            "provisionalSourceImages": stats["synonym_review_candidate"],
            "legacyOpenReference": stats["legacy_open_reference"],
            "synonymReviewCandidates": stats["synonym_review_candidate"],
            "placeholdersOrArchetypes": stats["placeholder_or_archetype"],
            "coveragePercent": round(100 * stats["species_specific_candidate"] / len(rows), 1),
            "verifiedCoveragePercent": round(100 * stats["verified_source_image"] / len(rows), 1),
            "provisionalCoveragePercent": round(100 * stats["synonym_review_candidate"] / len(rows), 1),
            "referenceLicenses": dict(licenses),
            "sourceModels": {key.removeprefix("model:"): value for key, value in sorted(stats.items()) if key.startswith("model:")},
            "placeholderReasons": dict(reasons.most_common(12)),
        }
    shared = {digest: sorted(names) for digest, names in image_species.items() if len(names) > 1}
    # Overlapping Thailand/Vietnam packs legitimately use the same species image for
    # the same scientific name. Different scientific names sharing one portrait are
    # ambiguous identity evidence and are rejected.
    for names in shared.values():
        if len(set(names)) > 1:
            errors.append("one verified source image assigned to multiple scientific names: " + ", ".join(sorted(set(names))[:6]))
    return report, sorted(set(errors))


def main() -> int:
    report, errors = audit(verify_local_media="--verify-local-media" in sys.argv)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    total_species = sum(p["species"] for p in report.values())
    total_covered = sum(p["speciesSpecificCandidates"] for p in report.values())
    total_verified = sum(p["verifiedSourceImages"] for p in report.values())
    total_provisional = sum(p["provisionalSourceImages"] for p in report.values())
    if "--report" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--report") + 1])
        report_doc = {
            "generated": "2026-11-27",
            "definitions": {
                "candidate": "pack row displays a non-archetype image whose exact-source rights evidence passes this gate; includes provisional rows",
                "verified": "candidate whose species identity evidence is an exact scientific name/taxon concept with no manual taxonomic-review flag",
                "provisional": "candidate admitted only through same-rank synonym evidence; manualReviewRequired remains true and it is not expert-verified",
                "staged": "candidate derivative is hash-documented in data/media/pack-media-release.json; see media gate",
                "live": "staged object is available on the production /packs media route; not asserted by this local report",
            },
            "packs": report,
            "totals": {
                "species": total_species,
                "candidateRows": total_covered,
                "verifiedRows": total_verified,
                "provisionalRows": total_provisional,
                "candidatePercent": round(100 * total_covered / total_species, 1),
                "verifiedPercent": round(100 * total_verified / total_species, 1),
                "provisionalPercent": round(100 * total_provisional / total_species, 1),
                "gateErrorCount": len(errors),
            },
            "gateErrors": errors,
        }
        out.write_text(json.dumps(report_doc, indent=2, sort_keys=True) + "\n")
    print(f"total candidate coverage: {total_covered}/{total_species} ({100 * total_covered / total_species:.1f}%); strict verified {total_verified}, provisional synonym-review {total_provisional}")
    if errors:
        print(f"image rights/provenance gate errors: {len(errors)}", file=sys.stderr)
        for issue in errors[:30]:
            print(issue, file=sys.stderr)
        if len(errors) > 30:
            print(f"... {len(errors) - 30} more", file=sys.stderr)
        return 1
    print("image rights/provenance gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
