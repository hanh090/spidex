#!/usr/bin/env python3
"""Acquire exact-match, rights-cleared species images from Wikimedia Commons.

The pipeline is deliberately conservative:
  * Wikidata taxon items must have the exact scientific name in P225;
  * the image must be that item's curated P18 image;
  * Commons file metadata must carry CC0/public-domain, CC BY, or CC BY-SA;
  * author/uploader, file-page URL, licence variant and licence URL are kept in
    both the acquisition manifest and pack provenance.

Usage:
  python3 scripts/acquire_commons_species_images.py --metadata   # polite API fetch
  python3 scripts/acquire_commons_species_images.py --download   # media only
  python3 scripts/acquire_commons_species_images.py --apply      # rewrite packs

`--run` performs all three. API snapshots and the final manifest are committed;
downloaded raster media and the temporary cache are not.
"""
import argparse
import concurrent.futures
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ("bird-vn", "butterfly-vn", "bird-th", "butterfly-th")
DATE = "2026-11-27"
MEDIA_DIR = ROOT / "data/media"
CACHE_DIR = MEDIA_DIR / "cache"
WD_CACHE = MEDIA_DIR / f"wikidata-p18-{DATE}.json"
COMMONS_CACHE = MEDIA_DIR / f"commons-fileinfo-{DATE}.json"
MANIFEST = MEDIA_DIR / f"commons-species-images-{DATE}.jsonl"
USER_AGENT = "SpidexFieldGuide/2.0 (species-image research; contact: team@spidex.io)"
WDQS = "https://query.wikidata.org/sparql"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
SPECIES_RANK = "http://www.wikidata.org/entity/Q7432"
TARGET_WIDTH = 640

SKIP_TITLE = re.compile(r"\b(distribution|range map|range_map|locator map|map of|habitat map)\b", re.I)
TAG = re.compile(r"<[^>]+>")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def clean_html(value: str) -> str:
    value = html.unescape(TAG.sub(" ", value or ""))
    return re.sub(r"\s+", " ", value).strip()


def strip_tracking(url: str) -> str:
    return url.split("?", 1)[0] if url else url


def http_json(url: str, retries: int = 4, timeout: int = 60) -> dict:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.loads(res.read().decode("utf-8"))
        except Exception as exc:
            if attempt + 1 == retries:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def http_bytes(url: str, timeout: int = 90) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        ctype = (res.headers.get("content-type") or "").split(";", 1)[0].lower()
        return res.read(), ctype


def load_pack_species() -> dict[str, list[dict]]:
    return {
        pack: [json.loads(line) for line in (ROOT / "public/packs" / pack / "species.ndjson").read_text().splitlines() if line.strip()]
        for pack in PACKS
    }


def sparql_literal(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def fetch_wikidata(names: list[str], force: bool = False) -> list[dict]:
    if WD_CACHE.exists() and not force:
        return json.loads(WD_CACHE.read_text())["rows"]
    rows: list[dict] = []
    for start in range(0, len(names), 100):
        chunk = names[start:start + 100]
        values = " ".join(sparql_literal(name) for name in chunk)
        query = (
            "SELECT ?taxonName ?item ?image ?rank WHERE {"
            f"VALUES ?taxonName {{ {values} }} "
            "?item wdt:P225 ?taxonName. "
            "OPTIONAL { ?item wdt:P18 ?image. } "
            "OPTIONAL { ?item wdt:P105 ?rank. }"
            "}"
        )
        url = WDQS + "?" + urllib.parse.urlencode({"format": "json", "query": query})
        data = http_json(url, timeout=90)
        for binding in data["results"]["bindings"]:
            rows.append({
                "taxonName": binding["taxonName"]["value"],
                "item": binding["item"]["value"],
                "image": binding.get("image", {}).get("value"),
                "rank": binding.get("rank", {}).get("value"),
            })
        print(f"wikidata {min(start + len(chunk), len(names))}/{len(names)}", flush=True)
        time.sleep(1.1)
    WD_CACHE.write_text(json.dumps({
        "retrieved": DATE,
        "endpoint": WDQS,
        "query": "exact wdt:P225 scientific names; optional curated wdt:P18 image and wdt:P105 rank",
        "rows": rows,
    }, ensure_ascii=False, indent=2) + "\n")
    return rows


def canonical_file_title(title: str) -> str:
    rest = title.split(":", 1)[1].replace("_", " ") if ":" in title else title.replace("_", " ")
    return "File:" + rest[:1].upper() + rest[1:]


def file_title_from_p18(url: str) -> str | None:
    marker = "/Special:FilePath/"
    if marker not in url:
        return None
    name = urllib.parse.unquote(url.split(marker, 1)[1]).split("?", 1)[0]
    return canonical_file_title("File:" + name)


def select_wikidata(rows: list[dict], names: list[str]) -> dict[str, dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["taxonName"]].append(row)
    selected = {}
    for name in names:
        candidates = grouped.get(name, [])
        species_rows = [row for row in candidates if row.get("rank") == SPECIES_RANK]
        pool = species_rows or candidates
        with_image = [row for row in pool if row.get("image")]
        if not candidates:
            selected[name] = {"sciName": name, "status": "no-wikidata-item"}
        elif not with_image:
            selected[name] = {
                "sciName": name, "status": "no-wikidata-image",
                "wikidataItem": sorted({row["item"] for row in pool})[0],
                "candidateItems": len({row["item"] for row in candidates}),
            }
        else:
            row = sorted(with_image, key=lambda r: (r["item"], r["image"]))[0]
            selected[name] = {
                "sciName": name,
                "status": "wikidata-image",
                "wikidataItem": row["item"],
                "wikidataImage": row["image"],
                "fileTitle": file_title_from_p18(row["image"]),
                "rank": row.get("rank"),
                "candidateItems": len({r["item"] for r in candidates}),
                "usedSpeciesRank": row.get("rank") == SPECIES_RANK,
            }
    return selected


def fetch_commons_info(titles: list[str], force: bool = False) -> dict[str, dict]:
    if COMMONS_CACHE.exists() and not force:
        return json.loads(COMMONS_CACHE.read_text())["files"]
    files: dict[str, dict] = {}
    for start in range(0, len(titles), 40):
        chunk = titles[start:start + 40]
        params = {
            "action": "query", "format": "json", "formatversion": "2",
            "prop": "imageinfo", "redirects": "1",
            "iiprop": "url|size|mime|extmetadata|user",
            "iiurlwidth": str(TARGET_WIDTH),
            "titles": "|".join(chunk),
        }
        data = http_json(COMMONS_API + "?" + urllib.parse.urlencode(params), timeout=60)
        for page in data.get("query", {}).get("pages", []):
            title = canonical_file_title(page.get("title", ""))
            item = {
                "title": title,
                "pageid": page.get("pageid"),
                "missing": bool(page.get("missing")),
            }
            if page.get("imageinfo"):
                ii = page["imageinfo"][0]
                meta = ii.get("extmetadata") or {}
                wanted = {}
                for key in ("License", "LicenseShortName", "LicenseUrl", "UsageTerms", "AttributionRequired", "Artist", "ObjectName", "Credit", "Restrictions"):
                    if key in meta:
                        wanted[key] = meta[key].get("value")
                item["imageinfo"] = {
                    "width": ii.get("width"), "height": ii.get("height"), "size": ii.get("size"),
                    "mime": ii.get("mime"), "url": strip_tracking(ii.get("url", "")),
                    "thumburl": strip_tracking(ii.get("thumburl", "")), "descriptionurl": ii.get("descriptionurl"),
                    "user": ii.get("user"), "extmetadata": wanted,
                }
            files[title] = item
        print(f"commons metadata {min(start + len(chunk), len(titles))}/{len(titles)}", flush=True)
        time.sleep(0.6)
    COMMONS_CACHE.write_text(json.dumps({
        "retrieved": DATE,
        "endpoint": COMMONS_API,
        "imageinfo": "url,size,mime,user,selected extmetadata; 640px thumbnail URL",
        "files": files,
    }, ensure_ascii=False, indent=2) + "\n")
    return files


def licence_family(code: str, short: str = "") -> str | None:
    value = (code or short or "").strip().lower().replace(" ", "-")
    if value in {"cc0", "cc0-1.0", "cc-zero", "cc-zero-1.0", "public-domain", "publicdomain", "pd"}:
        return "cc0" if value.startswith("cc") else "pd"
    if re.fullmatch(r"cc-by-sa-\d+(?:\.\d+)?(?:-.+)?", value):
        return "cc-by-sa"
    if re.fullmatch(r"cc-by-\d+(?:\.\d+)?(?:-.+)?", value):
        return "cc-by"
    return None


def licence_display(family: str, code: str, short: str) -> str:
    if short:
        return clean_html(short)
    if family == "cc0":
        return "CC0 1.0"
    if family == "pd":
        return "Public domain"
    version = re.search(r"(\d+(?:\.\d+)?)", code or "")
    stem = "CC BY-SA" if family == "cc-by-sa" else "CC BY"
    return stem + (f" {version.group(1)}" if version else "")


def build_records(names: list[str], selected: dict[str, dict], files: dict[str, dict]) -> dict[str, dict]:
    records: dict[str, dict] = {}
    for name in names:
        rec = dict(selected[name])
        if rec.get("status") == "wikidata-image":
            title = rec.get("fileTitle")
            info = files.get(canonical_file_title(title or ""), {}) if title else {}
            ii = info.get("imageinfo") or {}
            meta = ii.get("extmetadata") or {}
            code = (meta.get("License") or "").strip().lower()
            short = clean_html(meta.get("LicenseShortName") or "")
            family = licence_family(code, short)
            rec.update({
                "commonsTitle": title,
                "commonsPageId": info.get("pageid"),
                "filePageUrl": ii.get("descriptionurl"),
                "width": ii.get("width"), "height": ii.get("height"), "mime": ii.get("mime"),
                "originalUrl": ii.get("url"), "thumbUrl": ii.get("thumburl") or ii.get("url"),
                "uploader": ii.get("user"),
                "licenseVariant": code or short.lower(),
                "licenseShortName": short,
                "licenseUrl": meta.get("LicenseUrl"),
                "usageTerms": clean_html(meta.get("UsageTerms") or ""),
            })
            if not title or info.get("missing") or not ii:
                rec["status"] = "missing-commons-file"
            elif not family:
                rec["status"] = "license-rejected"
                rec["reason"] = f"unsupported or unclear license metadata: {code or short or 'unrecorded'}"
            elif (ii.get("width") or 0) < 240 or (ii.get("height") or 0) < 160:
                rec["status"] = "quality-rejected"
                rec["reason"] = "source image below minimum dimensions"
            elif SKIP_TITLE.search(title):
                rec["status"] = "quality-rejected"
                rec["reason"] = "map/distribution image, not a species portrait"
            else:
                artist = clean_html(meta.get("Artist") or "")
                if not artist or "no machine-readable author provided" in artist.lower():
                    rec["status"] = "attribution-rejected"
                    rec["reason"] = "Commons file lacks machine-readable author/artist metadata"
                else:
                    credit_name = artist
                    credit_basis = "artist"
                    rec.update({
                        "status": "accepted",
                        "licenseFamily": family,
                        "license": licence_display(family, code, short),
                        "creator": credit_name,
                        "creditBasis": credit_basis,
                        "credit": f"{credit_name}, Wikimedia Commons",
                    })
        records[name] = rec
    # A shared P18 file across synonym items is not enough evidence that it
    # represents split/lumped taxa as separate pack species. Hold all sides of
    # an ambiguous shared portrait for taxonomic review instead of guessing.
    by_title = defaultdict(list)
    for rec in records.values():
        if rec.get("status") == "accepted" and rec.get("commonsTitle"):
            by_title[rec["commonsTitle"]].append(rec)
    for shared in by_title.values():
        if len({rec["sciName"] for rec in shared}) > 1:
            for rec in shared:
                rec["status"] = "ambiguous-shared-image"
                rec["reason"] = "same Commons image is curated for multiple scientific names; synonym/split review required"
    return records


def extension_for(ctype: str, url: str) -> str | None:
    if ctype == "image/jpeg": return "jpg"
    if ctype == "image/png": return "png"
    if ctype == "image/webp": return "webp"
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower().lstrip(".")
    return {"jpeg": "jpg", "jpg": "jpg", "png": "png", "webp": "webp"}.get(suffix)


def download_media(records: dict[str, dict], workers: int = 4, pause: float = 1.0) -> dict[str, dict]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    wanted = {}
    for rec in records.values():
        if rec.get("status") in {"accepted", "download-failed"} and rec.get("thumbUrl"):
            wanted[rec["thumbUrl"]] = rec
    print(f"downloading {len(wanted)} unique Commons media files", flush=True)

    def one(url: str) -> tuple[str, dict]:
        try:
            if workers <= 1:
                time.sleep(pause)
            blob, ctype = http_bytes(url)
            ext = extension_for(ctype, url)
            if not ext:
                return url, {"status": "download-failed", "reason": f"unsupported media type {ctype or 'unknown'}"}
            if len(blob) < 3000:
                return url, {"status": "download-failed", "reason": f"tiny media response {len(blob)} bytes"}
            digest = hashlib.sha256(blob).hexdigest()
            cache = CACHE_DIR / f"{digest}.{ext}"
            if not cache.exists():
                tmp = CACHE_DIR / f".{digest}.{ext}.tmp"
                tmp.write_bytes(blob)
                os.replace(tmp, cache)
            return url, {"status": "downloaded", "sha256": digest, "bytes": len(blob), "extension": ext, "cacheFile": cache.name}
        except Exception as exc:
            return url, {"status": "download-failed", "reason": str(exc)[:180]}

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one, url) for url in sorted(wanted)]
        for done, future in enumerate(concurrent.futures.as_completed(futures), 1):
            url, result = future.result()
            results[url] = result
            if done % 100 == 0:
                print(f"media {done}/{len(futures)}", flush=True)
    for rec in records.values():
        if rec.get("status") in {"accepted", "download-failed"}:
            result = results.get(rec["thumbUrl"], {"status": "download-failed", "reason": "not attempted"})
            rec.update(result)
    return records


def derivative_for(cache_file: str) -> tuple[Path, str, int] | None:
    """Return a compressed 640px WebP derivative, cached by source hash."""
    source = CACHE_DIR / cache_file
    out_dir = CACHE_DIR / "derived"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = source.name.rsplit(".", 1)[0]
    out = out_dir / f"{stem}.webp"
    if not out.exists():
        tmp = out_dir / f".{stem}.tmp.webp"
        cmd = ["magick", str(source), "-auto-orient", "-resize", "640x640>", "-strip", "-quality", "82", str(tmp)]
        result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
            tmp.unlink(missing_ok=True)
            return None
        os.replace(tmp, out)
    blob = out.read_bytes()
    return out, hashlib.sha256(blob).hexdigest(), len(blob)


def write_manifest(records: dict[str, dict]) -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("w", encoding="utf-8") as fh:
        for name in sorted(records):
            fh.write(json.dumps(records[name], ensure_ascii=False, sort_keys=True) + "\n")


def read_manifest() -> dict[str, dict]:
    return {json.loads(line)["sciName"]: json.loads(line) for line in MANIFEST.read_text().splitlines() if line.strip()}


def archetype_for(pack: str, row: dict) -> str:
    sys.path.insert(0, str(ROOT / "scripts"))
    from feed_th_plates_into_packs import bird_archetype, butterfly_archetype
    if pack.startswith("bird"):
        return bird_archetype(row.get("family"), row["sciName"])
    return butterfly_archetype(row.get("family"), row["sciName"].split()[0])


def aspect_for(pack: str) -> str:
    return "profile" if pack.startswith("bird") else "dorsal"


def remote_media_size(pack: str, rel: str) -> int | None:
    url = f"https://spidex-app.pages.dev/packs/{pack}/{rel}"
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as res:
            length = res.headers.get("content-length")
            return int(length) if length else None
    except Exception:
        return None


def measured_size_bytes(pack: str, rows: list[dict]) -> tuple[int, int, list[str]]:
    # Duplicate archetypes and shared portraits are downloaded once by the pack
    # cache, so manifest sizes count unique URLs rather than rows.
    missing = []
    sizes = []
    for field in ("thumbUrl", "fullUrl"):
        total = 0
        urls = sorted({(im.get(field) or im.get("thumbUrl")) for row in rows for im in row.get("images", [])})
        for rel in urls:
            path = ROOT / "public/packs" / pack / rel
            if path.exists():
                total += path.stat().st_size
            else:
                remote = remote_media_size(pack, rel)
                if remote is None:
                    missing.append(rel)
                else:
                    total += remote
        sizes.append(total)
    return sizes[0], sizes[1], sorted(set(missing))


def update_pack_manifest(pack: str, rows: list[dict], stats: Counter, write: bool) -> None:
    path = ROOT / "public/packs" / pack / "pack.json"
    manifest = json.loads(path.read_text())
    thumb, full, missing = measured_size_bytes(pack, rows)
    if missing:
        raise RuntimeError(f"{pack}: cannot measure {len(missing)} legacy media files: {missing[:4]}")
    total = len(rows)
    covered = total - stats["placeholder"]
    provisional = stats["inat_synonym_image"] + stats["gbif_synonym_image"]
    verified = covered - provisional
    manifest["version"] = int(manifest["version"]) + 1
    manifest["sizeBytes"] = {"thumb": thumb, "full": full}
    manifest["speciesCount"] = total
    note = (
        f"Preview checklist: {covered}/{total} species have species-specific image candidates with machine-recorded open licences and source pages: {verified} exact-name verified and {provisional} provisional synonym-mediated rows pending expert taxonomic review. "
        "Wikimedia Commons images were matched by exact scientific name through Wikidata P225/P18 or exact scientific-name Commons categories; iNaturalist and GBIF occurrence media use exact taxon concepts. Remaining species use archetypes pending verified rights-cleared images. "
        "Species accounts have not had expert field-guide review."
    )
    manifest.setdefault("releaseNotes", {})["en"] = note
    manifest.setdefault("sources", [])
    source = "Wikimedia Commons images matched through exact Wikidata scientific names (per-file CC0/PD/CC BY/CC BY-SA; data/media/commons-species-images-2026-11-27.jsonl)"
    if stats["commons_image"] and source not in manifest["sources"]:
        manifest["sources"].append(source)
    category_source = "Wikimedia Commons direct exact scientific-name category images (per-file CC0/PD/CC BY/CC BY-SA; data/media/commons-category-species-images-2026-11-27.jsonl)"
    if stats["commons_category_image"] and category_source not in manifest["sources"]:
        manifest["sources"].append(category_source)
    inat_source = "iNaturalist exact-name research-grade observation photos (per-photo CC0/CC BY/CC BY-SA; data/media/inat-species-images-2026-11-27.jsonl)"
    if stats["inat_image"] and inat_source not in manifest["sources"]:
        manifest["sources"].append(inat_source)
    inat_synonym_source = "iNaturalist research-grade observation photos through GBIF-recorded exact synonym mappings, manually review-flagged (per-photo CC0/CC BY/CC BY-SA; data/media/inat-synonym-species-images-2026-11-27.jsonl)"
    if stats["inat_synonym_image"] and inat_synonym_source not in manifest["sources"]:
        manifest["sources"].append(inat_synonym_source)
    gbif_source = "GBIF occurrence media with image-level CC0/PD/CC BY/CC BY-SA metadata and exact GBIF species-concept validation (data/media/gbif-species-images-2026-11-27.jsonl)"
    if (stats["gbif_image"] or stats["gbif_synonym_image"]) and gbif_source not in manifest["sources"]:
        manifest["sources"].append(gbif_source)
    if write:
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")


def read_records_jsonl(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {json.loads(line)["sciName"]: json.loads(line) for line in path.read_text().splitlines() if line.strip()}


def acquisition_record_sets() -> tuple[dict[str, dict], dict[str, dict], dict[str, dict], dict[str, dict], dict[str, dict]]:
    records = read_manifest()
    inat_records = read_records_jsonl(MEDIA_DIR / f"inat-species-images-{DATE}.jsonl")
    category_records = read_records_jsonl(MEDIA_DIR / f"commons-category-species-images-{DATE}.jsonl")
    inat_synonym_records = read_records_jsonl(MEDIA_DIR / f"inat-synonym-species-images-{DATE}.jsonl")
    gbif_records = read_records_jsonl(MEDIA_DIR / f"gbif-species-images-{DATE}.jsonl")
    return records, inat_records, category_records, inat_synonym_records, gbif_records


def source_profile(rec: dict) -> dict:
    source_system = rec.get("sourceSystem", "commons")
    if source_system == "inaturalist":
        return {
            "prefix": "inatsyn" if rec.get("taxonomyReview") else "inat",
            "counter": "inat_synonym_image" if rec.get("taxonomyReview") else "inat_image",
            "model": "inaturalist-photo",
            "match": "exact scientific name; research-grade iNaturalist observation",
            "identitySource": "iNaturalist",
            "identityUrl": rec.get("filePageUrl"),
            "referenceSource": "iNaturalist",
        }
    if source_system == "gbif":
        return {
            "prefix": "gbifsyn" if rec.get("taxonomyReview") else "gbif",
            "counter": "gbif_synonym_image" if rec.get("taxonomyReview") else "gbif_image",
            "model": "gbif-occurrence-media",
            "match": "exact GBIF species concept; occurrence-level open media licence",
            "identitySource": "GBIF",
            "identityUrl": "https://www.gbif.org/species/" + str(rec.get("gbifSpeciesKey") or ""),
            "referenceSource": "GBIF occurrence media",
        }
    if source_system == "commons-category":
        return {
            "prefix": "wmcat",
            "counter": "commons_category_image",
            "model": "wikimedia-commons-category-image",
            "match": "exact scientific-name Wikimedia Commons category; direct category member",
            "identitySource": "Wikimedia Commons category",
            "identityUrl": rec.get("categoryUrl"),
            "referenceSource": "Wikimedia Commons",
        }
    return {
        "prefix": "wmc",
        "counter": "commons_image",
        "model": "wikimedia-commons-image",
        "match": "exact scientific name via Wikidata P225; curated P18 image",
        "identitySource": "Wikidata",
        "identityUrl": rec.get("wikidataItem"),
        "referenceSource": "Wikimedia Commons",
    }


def failure_reason(commons_rec: dict, inat_rec: dict, category_rec: dict, inat_synonym_rec: dict, gbif_rec: dict) -> str:
    reason = commons_rec.get("status", "no-rights-cleared-image")
    if category_rec.get("status"):
        reason += "; commons-category:" + category_rec["status"]
    if inat_rec.get("status"):
        reason += "; inat:" + inat_rec["status"]
    if inat_synonym_rec.get("status"):
        reason += "; inat-synonym:" + inat_synonym_rec["status"]
    if gbif_rec.get("status"):
        reason += "; gbif:" + gbif_rec["status"]
    return reason


def trusted_existing_image(row: dict) -> str | None:
    plate = (row.get("provenance") or {}).get("plate") or {}
    images = row.get("images") or []
    non_archetype = [im for im in images if "archetype" not in im.get("thumbUrl", "") and "placeholder" not in im.get("thumbUrl", "")]
    trusted_models = {
        "wikimedia-commons-image": "commons_image",
        "inaturalist-photo": "inat_image",
        "wikimedia-commons-category-image": "commons_category_image",
        "gbif-occurrence-media": "gbif_image",
    }
    reference = (plate.get("referenceLicense") or "").lower()
    if non_archetype and not plate.get("placeholder") and reference in {"cc0", "pd", "cc-by", "cc-by-sa"}:
        if plate.get("model") == "inaturalist-photo" and plate.get("taxonomyReview"):
            return "inat_synonym_image"
        if plate.get("model") == "gbif-occurrence-media" and plate.get("taxonomyReview"):
            return "gbif_synonym_image"
        return trusted_models.get(plate.get("model"))
    return None


def trusted_acquisition_record(row: dict, record_sets: tuple[dict[str, dict], ...]) -> str | None:
    key = trusted_existing_image(row)
    if not key:
        return None
    plate = (row.get("provenance") or {}).get("plate") or {}
    for source_records in record_sets:
        rec = source_records.get(row["sciName"], {})
        if rec.get("status") == "downloaded" and rec.get("sha256") == plate.get("sourceSha256") and source_profile(rec)["model"] == plate.get("model"):
            return key
    return None


def apply_to_packs(write: bool = False) -> dict[str, Counter]:
    records, inat_records, category_records, inat_synonym_records, gbif_records = acquisition_record_sets()
    species = load_pack_species()
    stats: dict[str, Counter] = {}
    for pack, rows in species.items():
        counter: Counter = Counter()
        for row in rows:
            ambiguous_new_source = any(
                source_records.get(row["sciName"], {}).get("status") == "ambiguous-shared-image"
                for source_records in (records, category_records, inat_records, gbif_records, inat_synonym_records)
            )
            existing_key = None if ambiguous_new_source else trusted_acquisition_record(row, (records, category_records, inat_records, gbif_records, inat_synonym_records))
            if existing_key:
                # Do not overwrite established provenance with a lower-priority new source.
                counter[existing_key] += 1
                continue
            commons_rec = records.get(row["sciName"], {})
            inat_rec = inat_records.get(row["sciName"], {})
            category_rec = category_records.get(row["sciName"], {})
            inat_synonym_rec = inat_synonym_records.get(row["sciName"], {})
            gbif_rec = gbif_records.get(row["sciName"], {})
            rec = {}
            for candidate in (commons_rec, category_rec, inat_rec, gbif_rec, inat_synonym_rec):
                if candidate.get("status") == "downloaded" and candidate.get("sha256"):
                    rec = candidate
                    break
            if rec:
                derivative = derivative_for(rec["cacheFile"])
                if derivative:
                    derivative_path, derivative_hash, _derivative_bytes = derivative
                    ext = "webp"
                    media_hash = derivative_hash
                    source_path = derivative_path
                else:
                    ext = rec["extension"]
                    media_hash = rec["sha256"]
                    source_path = CACHE_DIR / rec["cacheFile"]
                profile = source_profile(rec)
                filename = f"img/{profile['prefix']}-{slugify(row['sciName'])}-{media_hash[:12]}.{ext}"
                dest = ROOT / "public/packs" / pack / filename
                if write:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if not dest.exists():
                        shutil.copyfile(source_path, dest)
                image = {
                    "id": f"{row['id']}-{profile['prefix']}",
                    "aspect": aspect_for(pack),
                    "credit": rec["credit"],
                    "license": rec["license"],
                    "thumbUrl": filename,
                    "fullUrl": filename,
                    "sourceUrl": rec.get("filePageUrl"),
                    "licenseUrl": rec.get("licenseUrl"),
                }
                if not image["licenseUrl"]:
                    image.pop("licenseUrl")
                row["images"] = [image]
                plate = row.setdefault("provenance", {}).setdefault("plate", {})
                plate.clear()
                plate.update({
                    "model": profile["model"],
                    "placeholder": False,
                    "match": rec.get("match") or profile["match"],
                    "identitySource": profile["identitySource"],
                    "identityUrl": profile["identityUrl"],
                    "referenceSource": profile["referenceSource"],
                    "referencePhotoUrl": rec.get("filePageUrl"),
                    "referenceAuthor": rec.get("creator"),
                    "referenceLicense": rec.get("licenseFamily"),
                    "referenceLicenseVariant": rec.get("licenseVariant"),
                    "referenceLicenseUrl": rec.get("licenseUrl"),
                    "referenceAttributionRequired": rec.get("licenseFamily") in {"cc-by", "cc-by-sa"},
                    "imageSha256": media_hash,
                    "sourceSha256": rec.get("sha256"),
                    "derivative": "640px max WebP q82" if derivative else "source thumbnail",
                    "width": rec.get("width"),
                    "height": rec.get("height"),
                    "sharpness": rec.get("sharpness"),
                    "retrieved": DATE,
                })
                if rec.get("taxonomyReview"):
                    plate["taxonomyReview"] = rec["taxonomyReview"]
                counter[profile["counter"]] += 1
            else:
                plate = (row.get("provenance") or {}).get("plate") or {}
                prior_ref = plate.get("referenceLicense") or plate.get("priorReferenceLicense")
                prior_source = plate.get("referenceSource") or plate.get("priorReferenceSource")
                # Do not present legacy/generated art with unrecorded or restricted
                # reference rights as a species portrait. The archetype is honest.
                arch = archetype_for(pack, row)
                row["images"] = [{
                    "id": f"{row['id']}-archetype",
                    "aspect": aspect_for(pack),
                    "credit": "Spidex archetype drawing - species plate pending",
                    "license": "CC-BY-SA-4.0",
                    "thumbUrl": arch,
                    "fullUrl": arch,
                }]
                row["provenance"]["plate"] = {
                    "model": "archetype-fallback",
                    # The placeholder's own reference licence is no longer the prior photo.
                    "referenceLicense": None,
                    "referenceSource": None,
                    "referencePhotoUrl": None,
                    "placeholder": True,
                    "withheldReason": failure_reason(commons_rec, inat_rec, category_rec, inat_synonym_rec, gbif_rec),
                    "priorReferenceLicense": prior_ref,
                    "priorReferenceSource": prior_source,
                }
                counter["placeholder"] += 1
        stats[pack] = counter
        if write:
            update_pack_manifest(pack, rows, counter, write)
            nd = ROOT / "public/packs" / pack / "species.ndjson"
            nd.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    return stats


def summarize(records: dict[str, dict]) -> None:
    counts = Counter(rec.get("status", "unknown") for rec in records.values())
    licences = Counter(rec.get("licenseFamily") for rec in records.values() if rec.get("status") in {"accepted", "downloaded"})
    print("status", dict(counts))
    print("accepted licences", dict(licences))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--run", action="store_true", help="metadata + download + apply")
    parser.add_argument("--force-metadata", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between serial media downloads when --workers=1")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.run:
        args.metadata = args.download = args.apply = True
    if not (args.metadata or args.download or args.apply):
        parser.error("choose --metadata, --download, --apply, or --run")

    species = load_pack_species()
    names = sorted({row["sciName"] for rows in species.values() for row in rows})
    print(f"unique scientific names: {len(names)}")

    if args.metadata:
        rows = fetch_wikidata(names, force=args.force_metadata)
        selected = select_wikidata(rows, names)
        titles = sorted({rec["fileTitle"] for rec in selected.values() if rec.get("fileTitle")})
        files = fetch_commons_info(titles, force=args.force_metadata)
        records = build_records(names, selected, files)
        write_manifest(records)
        summarize(records)
    if args.download:
        records = read_manifest()
        records = download_media(records, workers=args.workers, pause=args.pause)
        write_manifest(records)
        summarize(records)
    if args.apply:
        stats = apply_to_packs(write=args.write)
        print(json.dumps({pack: dict(counter) for pack, counter in stats.items()}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
