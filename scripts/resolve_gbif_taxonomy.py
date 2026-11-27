#!/usr/bin/env python3
"""Resolve unresolved pack names against exact GBIF name usages.

The resolver deliberately uses ``GET /v1/species?name=<name>`` rather than the
fuzzy species/match endpoint. Every downstream synonym-mediated image must carry
the exact source usage, accepted usage, GBIF backbone key when present, dataset
key/title, and a manual-review flag. Fuzzy or higher-rank matches are not used.

Usage:
  python3 scripts/resolve_gbif_taxonomy.py
"""
import argparse
import json
import os
import time
import urllib.parse
from pathlib import Path

import acquire_commons_species_images as common
from acquire_commons_category_images import base_unresolved_names

ROOT = common.ROOT
DATE = common.DATE
MEDIA_DIR = common.MEDIA_DIR
OUT = MEDIA_DIR / f"gbif-taxonomy-resolution-{DATE}.json"
API = "https://api.gbif.org/v1"
BACKBONE_DATASET = "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c"
SYNONYM_STATUSES = {"SYNONYM", "HOMOTYPIC_SYNONYM", "HETEROTYPIC_SYNONYM"}


def gbif_json(path: str, params: dict | None = None, timeout: int = 45) -> dict:
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return common.http_json(url, retries=3, timeout=timeout)


def load_existing() -> dict:
    if not OUT.exists():
        return {"rows": {}, "datasets": {}}
    data = json.loads(OUT.read_text())
    return {"rows": data.get("rows") or {}, "datasets": data.get("datasets") or {}}


def write_resolution(rows: dict[str, dict], datasets: dict[str, dict]) -> None:
    doc = {
        "retrieved": DATE,
        "endpoint": API,
        "method": "exact canonical-name lookup through GET /v1/species?name=; fuzzy species/match results are not used as synonym evidence",
        "backboneDatasetKey": BACKBONE_DATASET,
        "rows": {name: rows[name] for name in sorted(rows)},
        "datasets": {key: datasets[key] for key in sorted(datasets)},
    }
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, OUT)


def expected_rank(name: str) -> str:
    if "×" in name or " x " in name.lower():
        return "HYBRID"
    return "SPECIES" if len(name.split()) == 2 else "INFRASPECIFIC"


def usage_summary(row: dict) -> dict:
    keys = (
        "key", "nubKey", "datasetKey", "constituentKey", "scientificName", "canonicalName", "authorship",
        "rank", "taxonomicStatus", "acceptedKey", "accepted", "basionymKey", "basionym", "species",
        "speciesKey", "family", "order", "class", "taxonID", "references",
    )
    return {key: row.get(key) for key in keys if row.get(key) is not None}


def exact_usages(name: str, response_rows: list[dict]) -> list[dict]:
    return [row for row in response_rows if row.get("canonicalName") == name and row.get("nameType", "SCIENTIFIC") == "SCIENTIFIC"]


def rank_compatible(name: str, row: dict) -> bool:
    expected = expected_rank(name)
    rank = row.get("rank")
    if expected == "SPECIES":
        return rank == "SPECIES"
    if expected == "INFRASPECIFIC":
        return rank in {"SUBSPECIES", "VARIETY", "FORM"}
    if expected == "HYBRID":
        return rank in {"SPECIES", "HYBRID", None}
    return False


def accepted_target(row: dict) -> tuple[int | None, str | None]:
    accepted_key = row.get("acceptedKey")
    accepted = row.get("accepted")
    canonical = row.get("species")
    if row.get("rank") in {"SUBSPECIES", "VARIETY", "FORM"} and accepted:
        # The species field is the binomial parent, not enough evidence for an
        # infraspecific target. The accepted usage is fetched separately below.
        canonical = None
    return accepted_key, canonical or accepted


def classify_exact_usages(name: str, rows: list[dict]) -> dict:
    exact = exact_usages(name, rows)
    compatible = [row for row in exact if rank_compatible(name, row)]
    backbone_rows = [row for row in compatible if row.get("datasetKey") == BACKBONE_DATASET]
    exact_accepted = [row for row in compatible if row.get("taxonomicStatus") == "ACCEPTED"]
    exact_synonyms = [row for row in compatible if row.get("taxonomicStatus") in SYNONYM_STATUSES and row.get("acceptedKey")]
    base = {
        "sciName": name,
        "retrieved": DATE,
        "exactUsageCount": len(exact),
        "compatibleUsageCount": len(compatible),
        "exactAcceptedUsages": [usage_summary(row) for row in exact_accepted[:8]],
        "exactSynonymUsages": [usage_summary(row) for row in exact_synonyms[:8]],
    }
    backbone_synonyms = [row for row in backbone_rows if row.get("taxonomicStatus") in SYNONYM_STATUSES and row.get("acceptedKey")]
    backbone_accepted = [row for row in backbone_rows if row.get("taxonomicStatus") == "ACCEPTED"]
    if backbone_accepted:
        row = backbone_accepted[0]
        base.update({
            "status": "exact-accepted",
            "queryName": name,
            "queryUsageKey": row.get("key"),
            "queryAcceptedUsageKey": row.get("key"),
            "manualReviewRequired": False,
            "reviewReason": "exact canonical name is accepted in the GBIF backbone taxonomy",
            "backboneUsage": usage_summary(row),
        })
        return base
    synonym_pool = backbone_synonyms or exact_synonyms
    if synonym_pool:
        targets = {(row.get("acceptedKey"), row.get("accepted")) for row in synonym_pool}
        nub_targets = {row.get("nubKey") for row in synonym_pool if row.get("nubKey")}
        if len(targets) == 1 or len(nub_targets) == 1:
            row = backbone_synonyms[0] if backbone_synonyms else sorted(synonym_pool, key=lambda item: (item.get("datasetKey") or "", item.get("key") or 0))[0]
            accepted_key, accepted_name = accepted_target(row)
            base.update({
                "status": "exact-synonym",
                "queryName": accepted_name,
                "queryUsageKey": row.get("key"),
                "queryAcceptedUsageKey": accepted_key,
                "manualReviewRequired": True,
                "reviewReason": "pack name is an exact synonym usage mapped to an accepted name; taxonomic equivalence requires human review",
                "backboneUsage": usage_summary(row) if backbone_synonyms else None,
                "synonymEvidenceCount": len(synonym_pool),
                "independentDatasetCount": len({item.get("datasetKey") for item in synonym_pool}),
            })
            return base
        base.update({
            "status": "ambiguous-taxonomy",
            "manualReviewRequired": True,
            "reviewReason": "exact name usages map to multiple accepted taxa",
            "conflictingTargets": sorted(({"key": key, "accepted": accepted} for key, accepted in targets), key=lambda item: (item["key"] or 0, item["accepted"] or "")),
        })
        return base
    if exact_accepted:
        base.update({
            "status": "accepted-outside-backbone",
            "queryName": name,
            "manualReviewRequired": True,
            "reviewReason": "exact canonical name is accepted in a non-backbone checklist but is not an exact GBIF backbone species usage",
        })
        return base
    base.update({
        "status": "no-exact-gbif-usage",
        "manualReviewRequired": True,
        "reviewReason": "no exact canonical scientific-name usage at species/infraspecific rank",
    })
    return base


def fetch_exact_rows(name: str) -> list[dict]:
    data = gbif_json("/species", {"name": name, "limit": 100})
    return data.get("results") or []


def fetch_accepted_usage(key: int) -> dict | None:
    try:
        return gbif_json(f"/species/{key}", timeout=30)
    except Exception:
        return None


def resolve(names: list[str], pause: float = 0.55) -> tuple[dict[str, dict], dict[str, dict]]:
    state = load_existing()
    rows = state["rows"]
    datasets = state["datasets"]
    todo = [name for name in names if name not in rows]
    for index, name in enumerate(todo, 1):
        try:
            exact_rows = fetch_exact_rows(name)
            row = classify_exact_usages(name, exact_rows)
            if row.get("status") == "exact-synonym" and row.get("queryAcceptedUsageKey"):
                accepted = fetch_accepted_usage(row["queryAcceptedUsageKey"])
                if accepted:
                    row["acceptedUsage"] = usage_summary(accepted)
                    row["queryName"] = accepted.get("canonicalName") or row.get("queryName")
                time.sleep(0.25)
            rows[name] = row
        except Exception as exc:
            rows[name] = {"sciName": name, "status": "api-error", "reason": str(exc)[:180], "retrieved": DATE}
        dataset_keys = set()
        for field in ("backboneUsage",):
            usage = rows[name].get(field) or {}
            dataset_keys.update(key for key in (usage.get("datasetKey"), usage.get("constituentKey")) if key)
        for usage in rows[name].get("exactAcceptedUsages", []) + rows[name].get("exactSynonymUsages", []):
            dataset_keys.update(key for key in (usage.get("datasetKey"), usage.get("constituentKey")) if key)
        for dataset_key in sorted(dataset_keys):
            if dataset_key not in datasets:
                try:
                    dataset = gbif_json(f"/dataset/{dataset_key}", timeout=30)
                    datasets[dataset_key] = {
                        "title": dataset.get("title"),
                        "type": dataset.get("type"),
                        "publishingOrganizationKey": dataset.get("publishingOrganizationKey"),
                        "homepage": dataset.get("homepage"),
                    }
                except Exception as exc:
                    datasets[dataset_key] = {"title": None, "fetchError": str(exc)[:120]}
                time.sleep(0.2)
        if index % 10 == 0 or index == len(todo):
            write_resolution(rows, datasets)
            print(f"gbif taxonomy {index}/{len(todo)}", flush=True)
        time.sleep(pause)
    write_resolution(rows, datasets)
    return rows, datasets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pause", type=float, default=0.55)
    args = parser.parse_args()
    names = base_unresolved_names()
    print(f"gbif exact taxonomy resolution: {len(names)} unresolved unique scientific names", flush=True)
    rows, _datasets = resolve(names, pause=args.pause)
    counts = {}
    for row in rows.values():
        counts[row.get("status", "unknown")] = counts.get(row.get("status", "unknown"), 0) + 1
    print("status", dict(sorted(counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
