#!/usr/bin/env python3
"""Acquire exact-name species images from direct Wikimedia Commons taxon categories.

This supplements the curated Wikidata P18 pipeline. Identity evidence is narrower
and explicit: the file must be a direct member of ``Category:<exact pack scientific
name>`` on Commons. Files still need machine-readable author metadata and a
CC0/public-domain/CC-BY/CC-BY-SA licence. Maps, tiny files, unclear licences,
missing attribution, very soft/blurred rasters, and one file selected for multiple
scientific names are rejected.

Usage:
  python3 scripts/acquire_commons_category_images.py --metadata
  python3 scripts/acquire_commons_category_images.py --download
  python3 scripts/acquire_commons_category_images.py --run
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

import acquire_commons_species_images as common

ROOT = common.ROOT
DATE = common.DATE
MEDIA_DIR = common.MEDIA_DIR
CACHE_DIR = common.CACHE_DIR
CATEGORY_CACHE = MEDIA_DIR / f"commons-category-info-{DATE}.json"
MEMBERS_CACHE = MEDIA_DIR / f"commons-category-members-{DATE}.json"
FILEINFO_CACHE = MEDIA_DIR / f"commons-category-fileinfo-{DATE}.json"
MANIFEST = MEDIA_DIR / f"commons-category-species-images-{DATE}.jsonl"
COMMONS_API = common.COMMONS_API
MAX_CATEGORY_FILES = 200
MAX_DOWNLOAD_ATTEMPTS = 3
MIN_SHARPNESS = 80.0
OPEN_MIME = {"image/jpeg", "image/png", "image/webp"}
NON_PORTRAIT_TITLE = re.compile(r"\b(sonogram|spectrogram|sound recording|distribution map|range map)\b", re.I)
CATEGORY_STOPWORDS = {
    "images", "image", "pictures", "picture", "photos", "photographs", "files", "media", "specimens",
    "uploaded", "reviewed", "missing", "with", "from", "of", "in", "by", "type", "paratypes", "license",
    "licence", "featured", "quality", "valued", "self-published", "taken", "donated",
}


def read_jsonl(path: Path = MANIFEST) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {json.loads(line)["sciName"]: json.loads(line) for line in path.read_text().splitlines() if line.strip()}


def write_jsonl(records: dict[str, dict], path: Path = MANIFEST) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for name in sorted(records):
            fh.write(json.dumps(records[name], ensure_ascii=False, sort_keys=True) + "\n")


def load_cache(path: Path, key: str) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text()).get(key) or {}


def write_cache(path: Path, key: str, value: dict, description: str) -> None:
    doc = {"retrieved": DATE, "endpoint": COMMONS_API, "description": description, key: value}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def base_unresolved_names() -> list[str]:
    """Stable item-81 input cohort: names not already downloaded from either exact source."""
    commons = common.read_manifest()
    inat_path = MEDIA_DIR / f"inat-species-images-{DATE}.jsonl"
    inat = read_jsonl(inat_path)
    return sorted(
        name for name, rec in commons.items()
        if rec.get("status") != "downloaded" and inat.get(name, {}).get("status") != "downloaded"
    )


def commons_api(params: dict, timeout: int = 60) -> dict:
    return common.http_json(COMMONS_API + "?" + urllib.parse.urlencode(params), timeout=timeout)


def fetch_category_info(names: list[str], force: bool = False) -> dict[str, dict]:
    cached = {} if force else load_cache(CATEGORY_CACHE, "categories")
    missing = [name for name in names if name not in cached]
    for start in range(0, len(missing), 40):
        chunk = missing[start:start + 40]
        params = {
            "action": "query", "format": "json", "formatversion": "2",
            "prop": "categoryinfo", "titles": "|".join("Category:" + name for name in chunk),
        }
        data = commons_api(params)
        pages = data.get("query", {}).get("pages", [])
        by_title = {page.get("title"): page for page in pages}
        for name in chunk:
            title = "Category:" + name
            page = by_title.get(title, {})
            info = page.get("categoryinfo") or {}
            cached[name] = {
                "categoryTitle": title,
                "exists": not bool(page.get("missing")),
                "pageid": page.get("pageid"),
                "files": info.get("files", 0),
                "size": info.get("size", 0),
                "subcats": info.get("subcats", 0),
                "pages": info.get("pages", 0),
            }
        write_cache(CATEGORY_CACHE, "categories", cached, "existence and member counts for exact scientific-name Commons categories")
        print(f"commons category info {min(start + len(chunk), len(missing))}/{len(missing)}", flush=True)
        time.sleep(0.65)
    return {name: cached[name] for name in names}


def fetch_category_members(names: list[str], categories: dict[str, dict], force: bool = False) -> dict[str, dict]:
    cached = {} if force else load_cache(MEMBERS_CACHE, "members")
    wanted = [name for name in names if categories.get(name, {}).get("exists") and categories[name].get("files", 0) > 0]
    todo = [name for name in wanted if name not in cached]
    for done, name in enumerate(todo, 1):
        titles: list[str] = []
        continuation: dict[str, str] = {}
        truncated = False
        while len(titles) < MAX_CATEGORY_FILES:
            params = {
                "action": "query", "format": "json", "formatversion": "2",
                "list": "categorymembers", "cmtitle": "Category:" + name,
                "cmtype": "file", "cmprop": "ids|title|type|timestamp", "cmlimit": "100",
            }
            params.update(continuation)
            data = commons_api(params)
            for member in data.get("query", {}).get("categorymembers", []):
                title = member.get("title")
                if title and title.startswith("File:") and title not in titles:
                    titles.append(title)
            if "continue" not in data or len(titles) >= MAX_CATEGORY_FILES:
                truncated = "continue" in data
                break
            continuation = data["continue"]
        cached[name] = {
            "categoryTitle": "Category:" + name,
            "files": titles,
            "fileCount": len(titles),
            "truncated": truncated,
        }
        if done % 10 == 0 or done == len(todo):
            write_cache(MEMBERS_CACHE, "members", cached, "direct file members of exact scientific-name Commons categories")
        print(f"commons category members {done}/{len(todo)}", flush=True)
        time.sleep(0.65)
    write_cache(MEMBERS_CACHE, "members", cached, "direct file members of exact scientific-name Commons categories")
    return {name: cached.get(name, {"files": [], "fileCount": 0}) for name in names}


def fetch_fileinfo(titles: list[str], force: bool = False) -> dict[str, dict]:
    cached = {} if force else load_cache(FILEINFO_CACHE, "files")
    missing = [title for title in titles if common.canonical_file_title(title) not in cached]
    # MediaWiki category continuation is global across a multi-title response;
    # small batches plus a high climit avoid silently losing category evidence.
    batch_size = 10
    for start in range(0, len(missing), batch_size):
        chunk = missing[start:start + batch_size]
        params = {
            "action": "query", "format": "json", "formatversion": "2",
            "prop": "imageinfo|categories", "redirects": "1", "cllimit": "500",
            "iiprop": "url|size|mime|extmetadata|user", "iiurlwidth": str(common.TARGET_WIDTH),
            "titles": "|".join(chunk),
        }
        data = commons_api(params, timeout=90)
        for page in data.get("query", {}).get("pages", []):
            title = common.canonical_file_title(page.get("title", ""))
            item = {"title": title, "pageid": page.get("pageid"), "missing": bool(page.get("missing"))}
            if page.get("categories") is not None:
                item["categories"] = [cat.get("title") for cat in page.get("categories", []) if cat.get("title")]
            if page.get("imageinfo"):
                ii = page["imageinfo"][0]
                meta = ii.get("extmetadata") or {}
                wanted = {}
                for key in ("License", "LicenseShortName", "LicenseUrl", "UsageTerms", "AttributionRequired", "Artist", "ObjectName", "Credit", "Restrictions"):
                    if key in meta:
                        wanted[key] = meta[key].get("value")
                item["imageinfo"] = {
                    "width": ii.get("width"), "height": ii.get("height"), "size": ii.get("size"),
                    "mime": ii.get("mime"), "url": common.strip_tracking(ii.get("url", "")),
                    "thumburl": common.strip_tracking(ii.get("thumburl", "")), "descriptionurl": ii.get("descriptionurl"),
                    "user": ii.get("user"), "extmetadata": wanted,
                }
            cached[title] = item
        write_cache(FILEINFO_CACHE, "files", cached, "imageinfo, licence/author extmetadata, and visible categories for candidate exact-category files")
        print(f"commons category fileinfo {min(start + len(chunk), len(missing))}/{len(missing)}", flush=True)
        time.sleep(0.65)
    return {title: cached.get(common.canonical_file_title(title), {}) for title in titles}


def normalized_words(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value.lower())).strip()


def title_has_name(title: str, sci_name: str) -> bool:
    stem = re.sub(r"\.[a-z0-9]+$", "", title.split(":", 1)[-1], flags=re.I)
    return normalized_words(sci_name) in normalized_words(stem)


def category_quality(categories: list[str]) -> tuple[bool, bool, bool]:
    lowered = [cat.lower() for cat in categories]
    featured = any("featured picture" in cat and "candidate" not in cat for cat in lowered)
    quality = any("quality image" in cat and "candidate" not in cat for cat in lowered)
    valued = any("valued image" in cat and "candidate" not in cat for cat in lowered)
    return featured, quality, valued



TAXON_TITLE_RE = re.compile(r"\b([A-Z][a-z]{2,})\s+([a-z][a-z-]{2,})(?:\s+([a-z][a-z-]{2,}))?")
TITLE_FALSE_FIRST = {
    "adult", "breeding", "close", "dorsal", "female", "file", "image", "juvenile",
    "male", "non", "open", "photo", "plate", "under", "upper", "ventral",
}
TITLE_FALSE_SECOND = {
    "adult", "basking", "breeding", "cropped", "description", "dorsal", "female",
    "image", "juvenile", "male", "photo", "plate", "plumage", "position", "puddling",
    "ventral", "view", "wing", "wings",
}

def compact_latin(value: str) -> str:
    return re.sub(r"[^a-z]+", "", value.lower())

def title_taxon_mismatch(canonical_title: str, name: str) -> str | None:
    """Return conflicting Latin-looking title text, or None when no conflict is visible.

    Exact Commons category membership is strong evidence, but not enough when the
    visible file title names another species or an unidentified species. Common-name
    titles without a competing Latin binomial remain acceptable.
    """
    stem = canonical_title.split(":", 1)[-1].rsplit(".", 1)[0].replace("_", " ")
    if compact_latin(name) in compact_latin(stem):
        return None
    genus = name.split()[0]
    if re.search(r"\b" + re.escape(genus) + r"\s+sp\.?\b", stem):
        return genus + " sp."
    original_combo = re.search(r"\bas\s+([a-z][a-z-]{2,})\b", stem)
    if original_combo and original_combo.group(1) not in name.lower().split():
        return "as " + original_combo.group(1)
    for match in TAXON_TITLE_RE.finditer(stem):
        first, second, third = match.groups()
        if first.lower() in TITLE_FALSE_FIRST or second.lower() in TITLE_FALSE_SECOND:
            continue
        words = [first, second]
        if third and third.lower() not in TITLE_FALSE_SECOND:
            words.append(third)
        return " ".join(words)
    return None

def looks_like_taxon_category(category: str) -> str | None:
    rest = category.split(":", 1)[1] if ":" in category else category
    parts = rest.split()
    if len(parts) not in {2, 3}:
        return None
    if not parts[0][0].isupper() or any(not part[0].islower() for part in parts[1:]):
        return None
    lowered = {part.lower().strip("()-–—,.") for part in parts}
    if lowered & CATEGORY_STOPWORDS:
        return None
    if any(part.startswith(("CC-", "PD-", "GFDL")) for part in parts):
        return None
    return rest


def taxon_categories(categories: list[str]) -> set[str]:
    raw = {name for category in categories if (name := looks_like_taxon_category(category))}
    # Parent species plus one of its subspecies is one nested taxon concept, not
    # evidence that the file portrays two different species.
    return {
        name for name in raw
        if not any(other != name and other.startswith(name + " ") for other in raw)
    }


def unclear_attribution(artist: str) -> bool:
    normalized = normalized_words(artist)
    return normalized in {"unknown", "unknown author", "unknown author unknown author", "anonymous", "of plate unknown", "plate unknown"}


def candidate_from_file(name: str, title: str, info: dict, category: dict) -> tuple[dict | None, str]:
    canonical = common.canonical_file_title(title)
    ii = info.get("imageinfo") or {}
    meta = ii.get("extmetadata") or {}
    if info.get("missing") or not ii:
        return None, "missing-commons-file"
    code = (meta.get("License") or "").strip().lower()
    short = common.clean_html(meta.get("LicenseShortName") or "")
    family = common.licence_family(code, short)
    if not family:
        return None, "license-rejected"
    if ii.get("mime") not in OPEN_MIME:
        return None, "unsupported-media-type"
    if (ii.get("width") or 0) < 240 or (ii.get("height") or 0) < 160:
        return None, "tiny-rejected"
    if common.SKIP_TITLE.search(canonical):
        return None, "map-rejected"
    if NON_PORTRAIT_TITLE.search(canonical):
        return None, "not-species-portrait"
    if title_taxon_mismatch(canonical, name):
        return None, "conflicting-taxon-title"
    artist = common.clean_html(meta.get("Artist") or "")
    if not artist or "no machine-readable author provided" in artist.lower():
        return None, "attribution-rejected"
    if family in {"cc-by", "cc-by-sa"} and unclear_attribution(artist):
        return None, "attribution-rejected"
    categories = info.get("categories") or []
    taxa = taxon_categories(categories)
    if len(taxa) > 1:
        return None, "multi-taxon-categories"
    featured, quality, valued = category_quality(categories)
    exact_title = title_has_name(canonical, name)
    area = (ii.get("width") or 0) * (ii.get("height") or 0)
    # Human-reviewed Commons quality classes first, then exact filename evidence,
    # then resolution. Exact category membership remains the identity contract.
    score = (20 if featured else 0) + (12 if quality else 0) + (6 if valued else 0) + (8 if exact_title else 0) + min(area / 1_000_000, 20)
    rec = {
        "sciName": name,
        "status": "accepted",
        "sourceSystem": "commons-category",
        "match": "exact scientific-name Wikimedia Commons category; direct category member",
        "commonsCategory": category.get("categoryTitle") or "Category:" + name,
        "categoryPageId": category.get("pageid"),
        "categoryUrl": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote((category.get("categoryTitle") or "Category:" + name).replace(" ", "_"), safe=":_/"),
        "commonsTitle": canonical,
        "commonsPageId": info.get("pageid"),
        "filePageUrl": ii.get("descriptionurl"),
        "width": ii.get("width"), "height": ii.get("height"), "mime": ii.get("mime"),
        "originalUrl": ii.get("url"), "thumbUrl": ii.get("thumburl") or ii.get("url"),
        "uploader": ii.get("user"),
        "licenseVariant": code or short.lower(),
        "licenseShortName": short,
        "licenseFamily": family,
        "license": common.licence_display(family, code, short),
        "licenseUrl": meta.get("LicenseUrl"),
        "usageTerms": common.clean_html(meta.get("UsageTerms") or ""),
        "creator": artist,
        "creditBasis": "artist",
        "credit": f"{artist}, Wikimedia Commons",
        "exactTitleMatch": exact_title,
        "qualitySignals": {"featured": featured, "quality": quality, "valued": valued},
        "candidateScore": round(score, 3),
        "retrieved": DATE,
    }
    return rec, "accepted"


def build_records(names: list[str], categories: dict[str, dict], members: dict[str, dict], files: dict[str, dict]) -> dict[str, dict]:
    records: dict[str, dict] = {}
    for name in names:
        category = categories.get(name, {})
        if not category.get("exists"):
            records[name] = {"sciName": name, "status": "no-exact-commons-category", "retrieved": DATE}
            continue
        titles = (members.get(name) or {}).get("files") or []
        if not titles:
            records[name] = {
                "sciName": name, "status": "empty-exact-commons-category", "retrieved": DATE,
                "commonsCategory": category.get("categoryTitle"), "categoryPageId": category.get("pageid"),
                "categoryFiles": category.get("files", 0), "categorySubcats": category.get("subcats", 0),
            }
            continue
        candidates = []
        rejections = Counter()
        for title in titles:
            info = files.get(common.canonical_file_title(title), {})
            rec, status = candidate_from_file(name, title, info, category)
            if rec:
                candidates.append(rec)
            else:
                rejections[status] += 1
        if not candidates:
            records[name] = {
                "sciName": name, "status": "no-rights-cleared-category-file", "retrieved": DATE,
                "commonsCategory": category.get("categoryTitle"), "categoryPageId": category.get("pageid"),
                "categoryFiles": len(titles), "rejections": dict(rejections),
            }
            continue
        selected = sorted(candidates, key=lambda rec: rec["candidateScore"], reverse=True)[0]
        selected["categoryFiles"] = len(titles)
        selected["candidateCount"] = len(candidates)
        selected["rejections"] = dict(rejections)
        records[name] = selected
    # A portrait selected for two scientific names is ambiguous identity evidence.
    by_title = defaultdict(list)
    for rec in records.values():
        if rec.get("status") == "accepted" and rec.get("commonsTitle"):
            by_title[rec["commonsTitle"]].append(rec)
    for shared in by_title.values():
        if len({rec["sciName"] for rec in shared}) > 1:
            for rec in shared:
                rec["status"] = "ambiguous-shared-image"
                rec["reason"] = "same Commons category file selected for multiple scientific names; synonym/split review required"
    return records


def read_pgm(data: bytes) -> tuple[int, int, bytes]:
    tokens = []
    i = 0
    while len(tokens) < 4:
        while i < len(data) and data[i] in b" \t\r\n":
            i += 1
        if i < len(data) and data[i:i + 1] == b"#":
            i = data.index(b"\n", i) + 1
            continue
        j = i
        while j < len(data) and data[j] not in b" \t\r\n":
            j += 1
        tokens.append(data[i:j])
        i = j
    i += 1
    width, height, maxval = map(int, tokens[1:4])
    if tokens[0] != b"P5" or maxval != 255:
        raise ValueError("not an 8-bit binary PGM")
    return width, height, data[i:i + width * height]


def sharpness_score(path: Path) -> float:
    """Variance of a 3x3 Laplacian on a 256px grayscale render; low values are very soft."""
    data = subprocess.check_output([
        "magick", str(path), "-auto-orient", "-resize", "256x256>", "-colorspace", "Gray", "-depth", "8", "pgm:-",
    ], stderr=subprocess.DEVNULL)
    width, height, pixels = read_pgm(data)
    if width < 3 or height < 3:
        return 0.0
    values = []
    for y in range(1, height - 1):
        row = y * width
        for x in range(1, width - 1):
            i = row + x
            values.append(4 * pixels[i] - pixels[i - 1] - pixels[i + 1] - pixels[i - width] - pixels[i + width])
    mean = sum(values) / len(values)
    return sum((value - mean) ** 2 for value in values) / len(values)


def probe_candidate(rec: dict) -> dict:
    try:
        blob, ctype = common.http_bytes(rec["thumbUrl"])
        ext = common.extension_for(ctype, rec["thumbUrl"])
        if not ext:
            return {"status": "download-failed", "reason": f"unsupported media type {ctype or 'unknown'}"}
        if len(blob) < 3000:
            return {"status": "download-failed", "reason": f"tiny media response {len(blob)} bytes"}
        digest = hashlib.sha256(blob).hexdigest()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache = CACHE_DIR / f"{digest}.{ext}"
        if not cache.exists():
            tmp = CACHE_DIR / f".{digest}.{ext}.tmp"
            tmp.write_bytes(blob)
            os.replace(tmp, cache)
        sharpness = sharpness_score(cache)
        if sharpness < MIN_SHARPNESS:
            return {
                "status": "quality-rejected", "reason": f"downloaded thumbnail is very soft/blurred (Laplacian variance {sharpness:.1f})",
                "sha256": digest, "bytes": len(blob), "extension": ext, "cacheFile": cache.name, "sharpness": round(sharpness, 1),
            }
        return {
            "status": "downloaded", "sha256": digest, "bytes": len(blob), "extension": ext,
            "cacheFile": cache.name, "sharpness": round(sharpness, 1),
        }
    except Exception as exc:
        return {"status": "download-failed", "reason": str(exc)[:180]}


def download_media(records: dict[str, dict], workers: int = 3) -> dict[str, dict]:
    # The metadata stage ranks one best candidate per species. To avoid hiding a
    # quality failure behind a bulk download, probing is deliberately shallow here;
    # rejected candidates remain visible in the manifest for review.
    accepted = [rec for rec in records.values() if rec.get("status") in {"accepted", "download-failed", "quality-rejected"} and rec.get("thumbUrl")]
    print(f"downloading/probing {len(accepted)} Commons category media files", flush=True)

    def one(rec: dict) -> tuple[str, dict]:
        return rec["sciName"], probe_candidate(rec)

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for done, (name, result) in enumerate(pool.map(one, accepted), 1):
            # Never let an earlier quality rejection silently resurrect a bad file:
            # reprobe the immutable URL and keep the fresh result.
            records[name].update(result)
            if done % 20 == 0 or done == len(accepted):
                write_jsonl(records)
                print(f"commons category media {done}/{len(accepted)}", flush=True)
    write_jsonl(records)
    return records


def metadata(names: list[str], force: bool = False) -> dict[str, dict]:
    categories = fetch_category_info(names, force=force)
    members = fetch_category_members(names, categories, force=force)
    titles = sorted({title for row in members.values() for title in row.get("files", [])})
    files = fetch_fileinfo(titles, force=force)
    records = build_records(names, categories, members, files)
    write_jsonl(records)
    return records


def summarize(records: dict[str, dict]) -> None:
    print("status", dict(Counter(rec.get("status", "unknown") for rec in records.values())))
    print("accepted licences", dict(Counter(rec.get("licenseFamily") for rec in records.values() if rec.get("status") in {"accepted", "downloaded"})))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--run", action="store_true", help="metadata + download")
    parser.add_argument("--force-metadata", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.run:
        args.metadata = args.download = True
    if not (args.metadata or args.download):
        parser.error("choose --metadata, --download, or --run")

    names = base_unresolved_names()
    print(f"exact-category candidates: {len(names)} unresolved unique scientific names", flush=True)
    records = read_jsonl()
    if args.metadata:
        records = metadata(names, force=args.force_metadata)
        summarize(records)
    if args.download:
        if not records:
            records = read_jsonl()
        records = download_media(records, workers=args.workers)
        summarize(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
