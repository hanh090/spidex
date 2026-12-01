#!/usr/bin/env python3
"""Acquire species images from GBIF occurrence-level media metadata.

Only exact GBIF taxonomy rows from resolve_gbif_taxonomy.py are used. The media
object itself must carry an open CC0/public-domain/CC-BY/CC-BY-SA licence plus
creator or rights-holder metadata; dataset licences are never substituted.
Occurrences must resolve to the exact target species concept, not merely a genus,
higher taxon, or fuzzy match. Synonym-mediated rows retain explicit manual-review
taxonomy evidence.
"""
import argparse
import concurrent.futures
import hashlib
import json
import re
import subprocess
import time
import urllib.parse
from collections import Counter
from pathlib import Path

import acquire_commons_species_images as common
import acquire_inat_species_images as inat
import acquire_commons_category_images as category_acquisition
from acquire_commons_category_images import base_unresolved_names, read_jsonl as read_category_jsonl
from acquire_synonym_inat_species_images import same_rank_target, synonym_equivalence_class, taxonomy_review
from resolve_gbif_taxonomy import expected_rank

ROOT = common.ROOT
DATE = common.DATE
MEDIA_DIR = common.MEDIA_DIR
API = "https://api.gbif.org/v1"
TAXONOMY = MEDIA_DIR / f"gbif-taxonomy-resolution-{DATE}.json"
OCCURRENCE_CACHE = common.CACHE_DIR / f"gbif-occurrence-media-{DATE}.json"
MANIFEST = MEDIA_DIR / f"gbif-species-images-{DATE}.jsonl"
EXACT_MATCH = "exact GBIF species concept; occurrence-level open media licence"
SYNONYM_MATCH = "synonym-mediated exact GBIF species concept; occurrence-level open media licence"
OPEN_MIME = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
NON_ORGANISM_MEDIA_TITLE = re.compile(r"\b(catalog(?:ue)?\s+vol|(?:accessions?|collector'?s)?\s*register\b|specimen\s+label|\btag\d*\b)", re.I)
NATURALIS_LABEL_SCAN_IDENTIFIER = re.compile(r"https://medialib\.naturalis\.nl/file/id/RMNH\.INS\.\d+_0001/")
# Manually reviewed GBIF media that show labels, drawers, registers, or specimen fragments rather than a usable organism portrait.
NON_ORGANISM_MEDIA_IDENTIFIERS = {
    "https://medialib.naturalis.nl/file/id/RMNH.INS.308426_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.378061_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.351871_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.375464_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.356202_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.356201_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.379181_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.304198_1/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.382459_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.382439_0001/format/large",
    "https://medialib.naturalis.nl/file/id/ZMA.INS.905895/format/large",
    "https://medialib.naturalis.nl/file/id/ZMA.INS.906059/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.309244_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.309189_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.382680_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.328709_0001/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.328601_0001/format/large",
    "https://data.nhm.ac.uk/media/9b6ca955-acde-46b3-b962-d4a878d5c976",
    "https://mediaphoto.mnhn.fr/media/1683209629931JFRlZM6NN1b0ISXO",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.304199_1/format/large",
    "https://medialib.naturalis.nl/file/id/RMNH.INS.390625_0002/format/large",
    "https://medialib.naturalis.nl/file/id/ZMA.INS.906043/format/large",
    "https://medialib.naturalis.nl/file/id/ZMA.INS.906042/format/large",
}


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


def media_license(value: str) -> tuple[str, str, str] | None:
    text = (value or "").strip()
    low = urllib.parse.unquote(text).lower().rstrip("/")
    if "creativecommons.org/publicdomain/zero/" in low or low in {"cc0", "cc0 1.0"}:
        return "cc0", "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"
    if "publicdomain/mark/" in low or low in {"public domain", "publicdomain"}:
        return "pd", "Public domain", "https://creativecommons.org/publicdomain/mark/1.0/"
    match = re.search(r"creativecommons\.org/licenses/by-sa/(\d+(?:\.\d+)?)", low)
    if match:
        version = match.group(1)
        return "cc-by-sa", f"CC BY-SA {version}", f"https://creativecommons.org/licenses/by-sa/{version}/"
    match = re.search(r"creativecommons\.org/licenses/by/(\d+(?:\.\d+)?)", low)
    if match:
        version = match.group(1)
        return "cc-by", f"CC BY {version}", f"https://creativecommons.org/licenses/by/{version}/"
    return None


def occurrence_matches(occ: dict, name: str, query_name: str, target_key: int) -> bool:
    if expected_rank(name) == "SPECIES":
        return (
            occ.get("speciesKey") == target_key
            and occ.get("species") == query_name
            and occ.get("taxonRank") == "SPECIES"
        )
    parts = [occ.get("genericName"), occ.get("specificEpithet"), occ.get("infraspecificEpithet")]
    canonical = " ".join(part for part in parts if part)
    return canonical == query_name and occ.get("taxonKey") == target_key


def attribution(media: dict, occ: dict) -> str:
    value = media.get("creator") or media.get("rightsHolder") or occ.get("recordedBy") or ""
    value = common.clean_html(value).strip(" ©")
    if not value or value.lower() in {"unknown", "anonymous", "no known copyright restrictions"}:
        return ""
    return value


def candidate_from_occurrence(occ: dict, name: str, query_name: str, target_key: int) -> tuple[dict | None, str]:
    if not occurrence_matches(occ, name, query_name, target_key):
        return None, "not-exact-target-taxon"
    best = None
    rejection = "no-open-media-license"
    for index, media in enumerate(occ.get("media") or []):
        if media.get("type") not in {None, "StillImage"}:
            continue
        if media.get("identifier") in NON_ORGANISM_MEDIA_IDENTIFIERS or NATURALIS_LABEL_SCAN_IDENTIFIER.match(media.get("identifier") or ""):
            rejection = "non-organism-rejected"
            continue
        if NON_ORGANISM_MEDIA_TITLE.search(media.get("title") or ""):
            rejection = "non-organism-title-rejected"
            continue
        fmt = (media.get("format") or "").lower()
        if fmt and fmt not in OPEN_MIME:
            rejection = "unsupported-media-type"
            continue
        url = media.get("identifier") or ""
        if not url.startswith(("http://", "https://")):
            rejection = "media-url-missing"
            continue
        lic = media_license(media.get("license") or "")
        if not lic:
            continue
        creator = attribution(media, occ)
        if not creator:
            rejection = "attribution-rejected"
            continue
        family, display, license_url = lic
        score = (10 if media.get("references") else 0) + (5 if media.get("creator") else 0) + {"cc0": 4, "pd": 3, "cc-by": 2, "cc-by-sa": 1}[family]
        candidate = {
            "sciName": name,
            "status": "accepted",
            "sourceSystem": "gbif",
            "match": EXACT_MATCH if name == query_name else SYNONYM_MATCH,
            "gbifOccurrenceKey": occ.get("key"),
            "gbifTaxonKey": occ.get("taxonKey"),
            "gbifSpeciesKey": occ.get("speciesKey"),
            "verbatimScientificName": occ.get("scientificName"),
            "mediaIndex": index,
            "mediaUrl": url,
            "sourceUrl": media.get("references") or occ.get("references") or f"https://www.gbif.org/occurrence/{occ.get('key')}",
            "filePageUrl": media.get("references") or occ.get("references") or f"https://www.gbif.org/occurrence/{occ.get('key')}",
            "license": display,
            "licenseFamily": family,
            "licenseVariant": display,
            "licenseUrl": license_url,
            "creator": creator,
            "credit": creator + ", GBIF occurrence media",
            "rightsHolder": common.clean_html(media.get("rightsHolder") or ""),
            "datasetKey": occ.get("datasetKey"),
            "publishingOrgKey": occ.get("publishingOrgKey"),
            "institutionCode": occ.get("institutionCode"),
            "collectionCode": occ.get("collectionCode"),
            "catalogNumber": occ.get("catalogNumber"),
            "basisOfRecord": occ.get("basisOfRecord"),
            "eventDate": occ.get("eventDate"),
            "country": occ.get("country"),
            "score": score,
            "retrieved": DATE,
        }
        if best is None or score > best["score"]:
            best = candidate
    return best, "accepted" if best else rejection


def eligible_targets(names: list[str], rows: dict[str, dict]) -> tuple[dict[str, dict], dict[str, dict]]:
    eligible = {}
    rejected = {}
    for name in names:
        row = rows.get(name) or {}
        status = row.get("status")
        query = name if status == "exact-accepted" else row.get("queryName")
        key = row.get("queryUsageKey") if status == "exact-accepted" else row.get("queryAcceptedUsageKey")
        if status not in {"exact-accepted", "exact-synonym"} or not query or not key:
            rejected[name] = {"sciName": name, "status": "no-usable-gbif-taxonomy", "taxonomyStatus": status, "retrieved": DATE}
        elif status == "exact-synonym" and not same_rank_target(name, query, row):
            rejected[name] = {"sciName": name, "status": "rank-changing-synonym-rejected", "queryName": query, "retrieved": DATE}
        elif status == "exact-synonym" and synonym_equivalence_class(name, query) == "different-epithet-taxon":
            rejected[name] = {"sciName": name, "status": "uncertain-different-epithet-synonym-rejected", "queryName": query, "retrieved": DATE}
        else:
            eligible[name] = {"queryName": query, "targetKey": key, "taxonomyRow": row, "synonym": status == "exact-synonym"}
    collisions = {}
    for name, item in eligible.items():
        collisions.setdefault((item["queryName"].lower(), item["targetKey"]), []).append(name)
    for names_for_target in collisions.values():
        if len(names_for_target) > 1:
            for name in names_for_target:
                item = eligible.pop(name)
                rejected[name] = {"sciName": name, "status": "gbif-target-collision-rejected", "queryName": item["queryName"], "collidesWith": sorted(x for x in names_for_target if x != name), "retrieved": DATE}
    return eligible, rejected


def fetch_occurrences(targets: dict[str, dict]) -> dict[str, list[dict]]:
    cache = json.loads(OCCURRENCE_CACHE.read_text())["queries"] if OCCURRENCE_CACHE.exists() else {}
    todo = [item["targetKey"] for item in targets.values() if str(item["targetKey"]) not in cache]
    for done, key in enumerate(sorted(set(todo)), 1):
        params = urllib.parse.urlencode({"taxon_key": key, "media_type": "StillImage", "limit": 100})
        try:
            data = common.http_json(f"{API}/occurrence/search?{params}", timeout=60)
            cache[str(key)] = {"resultCount": data.get("count"), "results": data.get("results") or []}
        except Exception as exc:
            cache[str(key)] = {"error": str(exc), "results": []}
        if done % 10 == 0 or done == len(set(todo)):
            OCCURRENCE_CACHE.write_text(json.dumps({"retrieved": DATE, "endpoint": API + "/occurrence/search", "query": "taxon_key plus media_type=StillImage; results filtered exactly locally", "queries": cache}, ensure_ascii=False, indent=2) + "\n")
        print(f"gbif occurrence media {done}/{len(set(todo))}", flush=True)
        time.sleep(0.55)
    OCCURRENCE_CACHE.write_text(json.dumps({"retrieved": DATE, "endpoint": API + "/occurrence/search", "query": "taxon_key plus media_type=StillImage; results filtered exactly locally", "queries": cache}, ensure_ascii=False, indent=2) + "\n")
    return cache


def metadata(names: list[str]) -> dict[str, dict]:
    rows, datasets = load_taxonomy()
    targets, rejected = eligible_targets(names, rows)
    records = load_jsonl()
    records.update(rejected)
    occurrence_cache = fetch_occurrences(targets)
    for name, item in sorted(targets.items()):
        query = item["queryName"]
        rows_for_key = (occurrence_cache.get(str(item["targetKey"])) or {}).get("results") or []
        candidates = []
        counts = Counter()
        for occ in rows_for_key:
            rec, status = candidate_from_occurrence(occ, name, query, item["targetKey"])
            counts[status] += 1
            if rec:
                candidates.append(rec)
        if candidates:
            rec = sorted(candidates, key=lambda row: row["score"], reverse=True)[0]
            rec["candidateMediaOccurrences"] = len(candidates)
            if item["synonym"]:
                rec["taxonomyReview"] = taxonomy_review(name, query, item["taxonomyRow"], datasets)
        else:
            rec = {
                "sciName": name, "status": "no-rights-cleared-gbif-media", "queryName": query,
                "gbifTargetKey": item["targetKey"], "occurrencesWithMedia": len(rows_for_key),
                "rejectionCounts": dict(counts), "retrieved": DATE,
            }
            if item["synonym"]:
                rec["taxonomyReview"] = taxonomy_review(name, query, item["taxonomyRow"], datasets)
        records[name] = rec
    write_jsonl(records)
    return records


def media_download_url(url: str) -> str:
    # IIIF links often use max; ask for a 640px-wide image where the syntax is explicit.
    url = re.sub(r"/full/max/0/default\.jpg$", "/full/640,/0/default.jpg", url)
    # GBIF exposes iNaturalist originals; use the provider's large derivative.
    return re.sub(r"/original\.(jpe?g|png|webp)$", r"/large.\1", url)


def image_dimensions(path: Path) -> tuple[int, int]:
    out = subprocess.check_output(["magick", "identify", "-format", "%w %h", str(path)], stderr=subprocess.DEVNULL)
    width, height = out.decode().strip().split()[:2]
    return int(width), int(height)


def gbif_image_cache_url(rec: dict) -> str:
    digest = hashlib.md5((rec.get("mediaUrl") or "").encode("utf-8")).hexdigest()
    return f"{API}/image/cache/occurrence/{rec.get('gbifOccurrenceKey')}/media/{digest}"


def inspect_downloaded_image(result: dict) -> dict:
    cache = common.CACHE_DIR / result["cacheFile"]
    try:
        width, height = image_dimensions(cache)
        sharpness = category_acquisition.sharpness_score(cache)
        result.update({"width": width, "height": height, "sharpness": round(sharpness, 1)})
        if width < 240 or height < 160:
            result.update({"status": "tiny-rejected", "reason": "downloaded media is below minimum dimensions"})
        elif sharpness < category_acquisition.MIN_SHARPNESS:
            result.update({"status": "quality-rejected", "reason": f"downloaded media is very soft/blurred (Laplacian variance {sharpness:.1f})"})
    except Exception as exc:
        result.update({"status": "download-failed", "reason": str(exc)[:180]})
    return result


def download_gbif_media(rec: dict) -> dict:
    result = inat.download_photo(media_download_url(rec["mediaUrl"]))
    if result.get("status") != "downloaded":
        cached = inat.download_photo(gbif_image_cache_url(rec))
        if cached.get("status") != "downloaded":
            result["cacheAttempt"] = {"url": gbif_image_cache_url(rec), "status": cached.get("status"), "reason": cached.get("reason")}
            return result
        result = cached
        result["downloadedVia"] = "gbif-image-cache"
        result["downloadUrl"] = gbif_image_cache_url(rec)
    return inspect_downloaded_image(result)


def download(records: dict[str, dict], workers: int = 2) -> dict[str, dict]:
    accepted = [rec for rec in records.values() if rec.get("status") in {"accepted", "download-failed"} and rec.get("mediaUrl")]
    print(f"downloading {len(accepted)} GBIF occurrence media files", flush=True)
    by_name = {rec["sciName"]: rec for rec in accepted}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for done, (name, result) in enumerate(pool.map(lambda rec: (rec["sciName"], download_gbif_media(rec)), accepted), 1):
            by_name[name].pop("reason", None)
            by_name[name].pop("cacheAttempt", None)
            by_name[name].update(result)
            if done % 10 == 0 or done == len(accepted):
                write_jsonl(records)
                print(f"gbif media {done}/{len(accepted)}", flush=True)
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
    print(f"GBIF candidates: {len(names)} unresolved unique scientific names", flush=True)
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
