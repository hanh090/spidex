#!/usr/bin/env python3
"""Acquire exact-taxon, openly licensed species photos from iNaturalist.

Conservative contract: research-grade observations only, exact scientific-name
match on the observation's species/hybrid taxon, per-photo CC0/CC BY/CC BY-SA,
and no substitution through synonyms. Metadata fetches are single-filed at
about one request/second in accordance with iNaturalist API guidance.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquire_commons_species_images as common

ROOT = common.ROOT
DATE = common.DATE
MANIFEST = common.MEDIA_DIR / f"inat-species-images-{DATE}.jsonl"
API = "https://api.inaturalist.org/v1/observations"
OPEN = {"cc0", "cc-by", "cc-by-sa"}
LICENSE_URL = {
    "cc0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "cc-by": "https://creativecommons.org/licenses/by/4.0/",
    "cc-by-sa": "https://creativecommons.org/licenses/by-sa/4.0/",
}
LICENSE_DISPLAY = {"cc0": "CC0 1.0", "cc-by": "CC BY 4.0", "cc-by-sa": "CC BY-SA 4.0"}


def read_jsonl(path):
    if not path.exists():
        return {}
    return {json.loads(line)["sciName"]: json.loads(line) for line in path.read_text().splitlines() if line.strip()}


def write_jsonl(path, records):
    with path.open("w", encoding="utf-8") as fh:
        for name in sorted(records):
            fh.write(json.dumps(records[name], ensure_ascii=False, sort_keys=True) + "\n")


def creator_from_attribution(attribution, obs):
    # iNaturalist's standard form is "(c) Name, some rights reserved (CC BY)".
    match = re.match(r"\(c\)\s*(.*?),\s*some rights reserved", attribution or "", re.I)
    if match and match.group(1).strip():
        return match.group(1).strip()
    user = obs.get("user") or {}
    return (user.get("name") or user.get("login") or "").strip()


def query_species(name, preferred_place_id=None):
    params = {
        "taxon_name": name,
        "quality_grade": "research",
        "photos": "true",
        "photo_license": "cc0,cc-by,cc-by-sa",
        "per_page": "30",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    try:
        data = common.http_json(url, retries=2, timeout=35)
    except Exception as exc:
        return {"sciName": name, "status": "api-error", "reason": str(exc)[:180]}
    candidates = []
    exact_names = set()
    for obs in data.get("results") or []:
        taxon = obs.get("taxon") or {}
        exact_names.add(taxon.get("name") or "")
        if taxon.get("name") != name or taxon.get("rank") not in {"species", "hybrid"}:
            continue
        for photo in obs.get("photos") or []:
            lic = (photo.get("license_code") or "").lower()
            dims = photo.get("original_dimensions") or {}
            area = (dims.get("width") or 0) * (dims.get("height") or 0)
            if lic in OPEN and (dims.get("width") or 0) >= 240 and (dims.get("height") or 0) >= 160:
                regional = bool(preferred_place_id and preferred_place_id in (obs.get("place_ids") or []))
                candidates.append((regional, area, obs, photo, dims))
    if not candidates:
        status = "no-exact-open-photo" if data.get("results") else "no-research-grade-results"
        return {"sciName": name, "status": status, "candidateTaxonNames": sorted(exact_names)[:8]}
    regional_match, _area, obs, photo, dims = sorted(candidates, key=lambda item: (item[0], item[1]), reverse=True)[0]
    creator = creator_from_attribution(photo.get("attribution"), obs)
    if not creator:
        return {"sciName": name, "status": "attribution-rejected", "reason": "photo lacks usable creator attribution"}
    lic = (photo.get("license_code") or "").lower()
    obs_url = obs.get("uri") or f"https://www.inaturalist.org/observations/{obs.get('id')}"
    return {
        "sciName": name,
        "status": "accepted",
        "sourceSystem": "inaturalist",
        "licenseFamily": lic,
        "license": LICENSE_DISPLAY[lic],
        "licenseVariant": lic + "-4.0" if lic != "cc0" else "cc0-1.0",
        "licenseUrl": LICENSE_URL[lic],
        "creator": creator,
        "credit": f"{creator}, iNaturalist",
        "observationId": obs.get("id"),
        "photoId": photo.get("id"),
        "taxonId": (obs.get("taxon") or {}).get("id"),
        "taxonName": (obs.get("taxon") or {}).get("name"),
        "taxonRank": (obs.get("taxon") or {}).get("rank"),
        "filePageUrl": obs_url,
        "thumbUrl": (photo.get("url") or "").replace("/square.", "/large.").replace("/medium.", "/large."),
        "width": dims.get("width"),
        "height": dims.get("height"),
        "retrieved": DATE,
        "regionalPlaceMatched": regional_match,
        "preferredPlaceId": preferred_place_id,
    }


def metadata(names, workers_pause=1.05, preferred_places=None, workers=1):
    records = read_jsonl(MANIFEST)
    todo = [name for name in names if records.get(name, {}).get("status") not in {"accepted", "downloaded", "no-exact-open-photo", "no-research-grade-results", "attribution-rejected", "download-failed"}]
    print(f"inaturalist metadata: {len(todo)} species remaining", flush=True)

    def one(name):
        return name, query_species(name, preferred_places.get(name) if isinstance(preferred_places, dict) else None)

    done = 0
    if workers <= 1:
        for name in todo:
            name, rec = one(name)
            records[name] = rec
            done += 1
            if done % 20 == 0 or done == len(todo):
                write_jsonl(MANIFEST, records)
                print(f"inat metadata {done}/{len(todo)}", flush=True)
            time.sleep(workers_pause)
    else:
        # Start fewer than 60 API requests/minute, while overlapping slow responses.
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = []
            for name in todo:
                futures.append(pool.submit(one, name))
                time.sleep(workers_pause)
            for future in concurrent.futures.as_completed(futures):
                name, rec = future.result()
                records[name] = rec
                done += 1
                if done % 20 == 0 or done == len(todo):
                    write_jsonl(MANIFEST, records)
                    print(f"inat metadata {done}/{len(todo)}", flush=True)
    write_jsonl(MANIFEST, records)
    return records


def download_photo(url):
    try:
        blob, ctype = common.http_bytes(url, timeout=90)
        ext = common.extension_for(ctype, url)
        if not ext or len(blob) < 3000:
            return {"status": "download-failed", "reason": f"unsupported or tiny response {ctype}"}
        digest = hashlib.sha256(blob).hexdigest()
        common.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path = common.CACHE_DIR / f"{digest}.{ext}"
        if not path.exists():
            tmp = common.CACHE_DIR / f".{digest}.{ext}.tmp"
            tmp.write_bytes(blob)
            os.replace(tmp, path)
        return {"status": "downloaded", "sha256": digest, "bytes": len(blob), "extension": ext, "cacheFile": path.name}
    except Exception as exc:
        return {"status": "download-failed", "reason": str(exc)[:180]}


def download(records, workers=2):
    accepted = [rec for rec in records.values() if rec.get("status") in {"accepted", "download-failed"} and rec.get("thumbUrl")]
    print(f"downloading {len(accepted)} iNaturalist photos")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda rec: download_photo(rec["thumbUrl"]), accepted))
    for rec, result in zip(accepted, results):
        rec.update(result)
    write_jsonl(MANIFEST, records)
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--metadata", action="store_true")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--metadata-workers", type=int, default=1)
    ap.add_argument("--skip-commons-download-failed", action="store_true")
    args = ap.parse_args()
    if not (args.metadata or args.download):
        ap.error("choose --metadata and/or --download")
    commons = common.read_manifest()
    # Fill only species Commons did not already ship; download-failed is included
    # because a second source is safer than waiting indefinitely for Wikimedia.
    names = sorted(name for name, rec in commons.items() if rec.get("status") != "downloaded")
    if args.skip_commons_download_failed:
        names = [name for name in names if commons[name].get("status") != "download-failed"]
    print(f"iNaturalist fallback candidates: {len(names)} unique names")
    records = read_jsonl(MANIFEST)
    if args.metadata:
        pack_rows = common.load_pack_species()
        region_by_pack = {"bird-vn": 6847, "butterfly-vn": 6847, "bird-th": 6967, "butterfly-th": 6967}
        places = {}
        for pack, rows in pack_rows.items():
            for row in rows:
                places.setdefault(row["sciName"], set()).add(region_by_pack[pack])
        preferred = {name: next(iter(ids)) for name, ids in places.items() if len(ids) == 1}
        records = metadata(names, preferred_places=preferred, workers=args.metadata_workers)
    if args.download:
        records = download(records, workers=args.workers)
    print("status", dict(Counter(rec.get("status") for rec in records.values())))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
