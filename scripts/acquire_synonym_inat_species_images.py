#!/usr/bin/env python3
"""Acquire research-grade iNaturalist photos through recorded exact synonym mappings.

This is not a fuzzy-name search. A pack name is eligible only when the local GBIF
exact-name resolution records an exact synonym usage and an accepted species or
infraspecific name at the same rank. Every accepted image carries the source
taxonomy evidence and remains flagged for manual taxonomic review. Conflicting
accepted names, higher-rank matches, parent/child rank changes, hybrids, and one
accepted taxon shared by multiple pack names are rejected.

Usage:
  python3 scripts/acquire_synonym_inat_species_images.py --metadata
  python3 scripts/acquire_synonym_inat_species_images.py --download
"""
import argparse
import concurrent.futures
import json
import time
import difflib
from collections import Counter
from pathlib import Path

import acquire_commons_species_images as common
import acquire_inat_species_images as inat
from acquire_commons_category_images import base_unresolved_names, read_jsonl as read_category_jsonl
from resolve_gbif_taxonomy import BACKBONE_DATASET, expected_rank

ROOT = common.ROOT
DATE = common.DATE
MEDIA_DIR = common.MEDIA_DIR
TAXONOMY = MEDIA_DIR / f"gbif-taxonomy-resolution-{DATE}.json"
MANIFEST = MEDIA_DIR / f"inat-synonym-species-images-{DATE}.jsonl"
MATCH = "synonym-mediated exact scientific name; research-grade iNaturalist observation"


def load_jsonl(path: Path = MANIFEST) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {json.loads(line)["sciName"]: json.loads(line) for line in path.read_text().splitlines() if line.strip()}


def write_jsonl(records: dict[str, dict], path: Path = MANIFEST) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for name in sorted(records):
            fh.write(json.dumps(records[name], ensure_ascii=False, sort_keys=True) + "\n")


def load_taxonomy() -> tuple[dict[str, dict], dict[str, dict]]:
    if not TAXONOMY.exists():
        return {}, {}
    data = json.loads(TAXONOMY.read_text())
    return data.get("rows") or {}, data.get("datasets") or {}


def same_rank_target(input_name: str, query_name: str, taxonomy_row: dict) -> bool:
    expected = expected_rank(input_name)
    accepted = taxonomy_row.get("acceptedUsage") or {}
    rank = accepted.get("rank")
    words = len(query_name.split())
    if expected == "SPECIES":
        return words == 2 and rank in {None, "SPECIES"}
    if expected == "INFRASPECIFIC":
        return words == 3 and rank in {None, "SUBSPECIES", "VARIETY", "FORM"}
    return False


def epithet_similarity(original: str, accepted: str) -> float:
    return difflib.SequenceMatcher(None, original.lower(), accepted.lower()).ratio()

def synonym_equivalence_class(input_name: str, query_name: str) -> str:
    original = input_name.split()
    accepted = query_name.split()
    if len(original) < 2 or len(accepted) < 2:
        return "not-comparable"
    same_epithet = epithet_similarity(original[1], accepted[1]) >= 0.78
    if original[0] == accepted[0] and same_epithet:
        return "orthographic-variant"
    if original[0] != accepted[0] and same_epithet:
        return "same-epithet-combination"
    return "different-epithet-taxon"

def dataset_evidence(taxonomy_row: dict, datasets: dict[str, dict]) -> list[dict]:
    seen = []
    for usage in taxonomy_row.get("exactSynonymUsages") or []:
        for key in (usage.get("datasetKey"), usage.get("constituentKey")):
            if key and key not in seen:
                seen.append(key)
    return [
        {"datasetKey": key, "title": (datasets.get(key) or {}).get("title")}
        for key in seen
    ]


def taxonomy_review(name: str, query_name: str, taxonomy_row: dict, datasets: dict[str, dict]) -> dict:
    backbone = taxonomy_row.get("backboneUsage") or {}
    accepted = taxonomy_row.get("acceptedUsage") or {}
    return {
        "originalName": name,
        "queryName": query_name,
        "sourceTaxonomy": "GBIF exact scientific-name usages",
        "backboneDatasetKey": BACKBONE_DATASET,
        "originalUsageKey": taxonomy_row.get("queryUsageKey"),
        "acceptedUsageKey": taxonomy_row.get("queryAcceptedUsageKey"),
        "acceptedScientificName": accepted.get("scientificName") or backbone.get("accepted"),
        "backboneUsageKey": backbone.get("key"),
        "manualReviewRequired": True,
        "reviewReason": taxonomy_row.get("reviewReason"),
        "independentDatasetCount": taxonomy_row.get("independentDatasetCount"),
        "synonymEvidenceCount": taxonomy_row.get("synonymEvidenceCount"),
        "datasetEvidence": dataset_evidence(taxonomy_row, datasets),
    }


def eligible_synonyms(names: list[str], taxonomy_rows: dict[str, dict], datasets: dict[str, dict]) -> tuple[dict[str, dict], dict[str, dict]]:
    eligible: dict[str, dict] = {}
    rejected: dict[str, dict] = {}
    for name in names:
        row = taxonomy_rows.get(name) or {}
        query_name = row.get("queryName")
        if row.get("status") != "exact-synonym" or not query_name:
            rejected[name] = {"sciName": name, "status": "no-usable-exact-synonym", "taxonomyStatus": row.get("status"), "retrieved": DATE}
            continue
        if not same_rank_target(name, query_name, row):
            rejected[name] = {
                "sciName": name, "status": "rank-changing-synonym-rejected", "queryName": query_name,
                "taxonomyReview": taxonomy_review(name, query_name, row, datasets), "retrieved": DATE,
            }
            continue
        equivalence = synonym_equivalence_class(name, query_name)
        if equivalence == "different-epithet-taxon":
            rejected[name] = {
                "sciName": name, "status": "uncertain-different-epithet-synonym-rejected", "queryName": query_name,
                "taxonomyReview": taxonomy_review(name, query_name, row, datasets), "retrieved": DATE,
            }
            continue
        eligible[name] = {"queryName": query_name, "taxonomyRow": row, "equivalence": equivalence}
    by_query: dict[str, list[str]] = {}
    for name, item in eligible.items():
        by_query.setdefault(item["queryName"].lower(), []).append(name)
    for names_for_query in by_query.values():
        if len(names_for_query) > 1:
            for name in names_for_query:
                item = eligible.pop(name)
                rejected[name] = {
                    "sciName": name,
                    "status": "accepted-taxon-collision-rejected",
                    "queryName": item["queryName"],
                    "collidesWith": sorted(other for other in names_for_query if other != name),
                    "retrieved": DATE,
                }
    return eligible, rejected


def metadata(names: list[str], workers_pause: float = 1.05) -> dict[str, dict]:
    taxonomy_rows, datasets = load_taxonomy()
    eligible, rejected = eligible_synonyms(names, taxonomy_rows, datasets)
    records = load_jsonl()
    records.update(rejected)
    todo = [name for name in sorted(eligible) if records.get(name, {}).get("status") not in {"accepted", "downloaded", "no-exact-open-photo", "no-research-grade-results", "attribution-rejected", "download-failed"}]
    print(f"synonym iNaturalist metadata: {len(todo)} species remaining of {len(eligible)} eligible", flush=True)
    pack_rows = common.load_pack_species()
    region_by_pack = {"bird-vn": 6847, "butterfly-vn": 6847, "bird-th": 6967, "butterfly-th": 6967}
    place_by_name = {}
    for pack, rows in pack_rows.items():
        for row in rows:
            place_by_name.setdefault(row["sciName"], region_by_pack[pack])
    for done, name in enumerate(todo, 1):
        item = eligible[name]
        query_name = item["queryName"]
        rec = inat.query_species(query_name, place_by_name.get(name))
        rec["queriedName"] = query_name
        rec["sciName"] = name
        if rec.get("status") == "accepted":
            rec["match"] = MATCH
            rec["taxonomyReview"] = taxonomy_review(name, query_name, item["taxonomyRow"], datasets)
            rec["taxonomyReview"]["equivalenceClass"] = item.get("equivalence")
        records[name] = rec
        if done % 15 == 0 or done == len(todo):
            write_jsonl(records)
            print(f"synonym inat metadata {done}/{len(todo)}", flush=True)
        time.sleep(workers_pause)
    write_jsonl(records)
    return records


def download(records: dict[str, dict], workers: int = 2) -> dict[str, dict]:
    accepted = [rec for rec in records.values() if rec.get("status") in {"accepted", "download-failed"} and rec.get("thumbUrl")]
    print(f"downloading {len(accepted)} synonym-mediated iNaturalist photos", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda rec: inat.download_photo(rec["thumbUrl"]), accepted))
    for rec, result in zip(accepted, results):
        rec.update(result)
    write_jsonl(records)
    return records


def summarize(records: dict[str, dict]) -> None:
    print("status", dict(Counter(rec.get("status", "unknown") for rec in records.values())))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if not (args.metadata or args.download):
        parser.error("choose --metadata and/or --download")
    names = base_unresolved_names()
    category = read_category_jsonl(MEDIA_DIR / f"commons-category-species-images-{DATE}.jsonl")
    names = [name for name in names if category.get(name, {}).get("status") != "downloaded"]
    print(f"synonym iNaturalist candidates: {len(names)} unresolved unique scientific names", flush=True)
    records = load_jsonl()
    if args.metadata:
        records = metadata(names)
        summarize(records)
    if args.download:
        records = download(records, workers=args.workers)
        summarize(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
