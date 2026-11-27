#!/usr/bin/env python3
"""Pack media availability gate and hosted-media manifest builder.

The release artifact is the union of git-tracked files under public/packs and
objects documented in data/media/pack-media-release.json for the R2-backed
/packs/<pack>/<path> route. The structural gate always checks that union;
--probe-base additionally verifies hosted objects through the real media route.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "public/packs"
MEDIA_MANIFEST = ROOT / "data/media/pack-media-release.json"
BUCKET = "spidex-packs"
PREFIX = "bundled"
USER_AGENT = "SpidexFieldGuide/2.0 (pack media release check)"
CONTENT_TYPES = {
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".avif": "image/avif",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def pack_ids() -> list[str]:
    return sorted(path.parent.name for path in PACKS_DIR.glob("*/pack.json"))


def tracked_pack_files() -> set[str]:
    out = subprocess.check_output(["git", "ls-files", "public/packs"], cwd=ROOT, text=True)
    return set(out.splitlines())


def clean_rel(rel: str) -> str | None:
    if not rel or rel.startswith(("http://", "https://", "/", "data:", "javascript:")):
        return None
    parts = rel.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    return rel


def refs_from_text(pack_json: str, species_ndjson: str) -> tuple[set[str], int, int, set[str]]:
    manifest = json.loads(pack_json)
    refs: set[str] = set()
    invalid: set[str] = set()

    def add(value: str | None) -> str | None:
        if not value:
            return None
        rel = clean_rel(value)
        if rel:
            refs.add(rel)
        else:
            invalid.add(value)
        return rel

    for trait in manifest.get("traitSchema", {}).get("traits", []):
        for option in trait.get("options", []):
            add(option.get("img"))
    rows = [json.loads(line) for line in species_ndjson.splitlines() if line.strip()]
    species_specific_rows = 0
    for row in rows:
        specific = False
        for image in row.get("images") or []:
            for field in ("thumbUrl", "fullUrl"):
                rel = add(image.get(field))
                if rel and "archetype" not in rel and "placeholder" not in rel:
                    specific = True
        if specific:
            species_specific_rows += 1
    return refs, len(rows), species_specific_rows, invalid


def scan_worktree() -> dict[str, dict]:
    scan = {}
    for pack in pack_ids():
        refs, rows, specific, invalid = refs_from_text(
            (PACKS_DIR / pack / "pack.json").read_text(),
            (PACKS_DIR / pack / "species.ndjson").read_text(),
        )
        scan[pack] = {"refs": refs, "speciesRows": rows, "speciesSpecificRows": specific, "invalidRefs": invalid}
    return scan


def git_show(ref: str, path: str) -> str | None:
    result = subprocess.run(
        ["git", "show", f"{ref}:{path}"], cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    return result.stdout if result.returncode == 0 else None


def refs_at_revision(ref: str, packs: list[str]) -> set[tuple[str, str]]:
    refs: set[tuple[str, str]] = set()
    for pack in packs:
        manifest = git_show(ref, f"public/packs/{pack}/pack.json")
        species = git_show(ref, f"public/packs/{pack}/species.ndjson")
        if manifest is None or species is None:
            continue
        try:
            pack_refs, _rows, _specific, _invalid = refs_from_text(manifest, species)
        except Exception:
            continue
        refs.update((pack, rel) for rel in pack_refs)
    return refs


def object_key(pack: str, rel: str) -> str:
    return f"{PREFIX}/{pack}/{rel}"


def validate_objects(objects: list[dict]) -> tuple[dict[tuple[str, str], dict], list[str]]:
    by_ref: dict[tuple[str, str], dict] = {}
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for i, obj in enumerate(objects):
        label = obj.get("key") or f"object[{i}]"
        pack = obj.get("pack")
        rel = obj.get("path")
        if not pack or not clean_rel(rel or ""):
            errors.append(f"{label}: invalid pack/path")
            continue
        if obj.get("key") != object_key(pack, rel):
            errors.append(f"{label}: key must be {object_key(pack, rel)}")
        if (pack, rel) in seen:
            errors.append(f"{label}: duplicate object")
        seen.add((pack, rel))
        if not HEX64.fullmatch(obj.get("sha256") or ""):
            errors.append(f"{label}: sha256 must be 64 lowercase hex characters")
        if not isinstance(obj.get("bytes"), int) or obj["bytes"] <= 0:
            errors.append(f"{label}: bytes must be a positive integer")
        expected_type = CONTENT_TYPES.get(Path(rel).suffix.lower())
        if not expected_type or obj.get("contentType") != expected_type:
            errors.append(f"{label}: contentType does not match {rel}")
        by_ref[(pack, rel)] = obj
    return by_ref, errors


def load_media_manifest(path: Path = MEDIA_MANIFEST) -> tuple[dict[tuple[str, str], dict], list[str], dict]:
    if not path.exists():
        return {}, [f"hosted media manifest missing: {path.relative_to(ROOT)}"], {}
    try:
        raw = json.loads(path.read_text())
    except Exception as exc:
        return {}, [f"hosted media manifest is not valid JSON: {exc}"], {}
    errors = []
    if raw.get("version") != 1:
        errors.append("hosted media manifest version must be 1")
    if raw.get("bucket") != BUCKET or raw.get("prefix") != PREFIX:
        errors.append(f"hosted media manifest must target {BUCKET}/{PREFIX}")
    objects = raw.get("objects")
    if not isinstance(objects, list):
        errors.append("hosted media manifest objects must be a list")
        objects = []
    by_ref, object_errors = validate_objects(objects)
    return by_ref, errors + object_errors, raw


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def write_media_manifest(scan: dict[str, dict], tracked: set[str], path: Path = MEDIA_MANIFEST) -> list[str]:
    errors: list[str] = []
    objects = []
    for pack in sorted(scan):
        for rel in sorted(scan[pack]["refs"]):
            public_path = f"public/packs/{pack}/{rel}"
            if public_path in tracked:
                continue
            local = PACKS_DIR / pack / rel
            if not local.exists():
                errors.append(f"{pack}/{rel}: untracked referenced media is not present locally")
                continue
            content_type = CONTENT_TYPES.get(local.suffix.lower())
            if not content_type:
                errors.append(f"{pack}/{rel}: unsupported media type")
                continue
            digest, size = sha256_file(local)
            objects.append({
                "pack": pack,
                "path": rel,
                "key": object_key(pack, rel),
                "sha256": digest,
                "bytes": size,
                "contentType": content_type,
            })
    if errors:
        return errors
    doc = {
        "version": 1,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "generator": "scripts/check_pack_media.py --write-manifest",
        "bucket": BUCKET,
        "prefix": PREFIX,
        "mediaRoute": "/packs/<pack>/<path>",
        "immutable": "Object bytes are immutable; changed media must use a new object key.",
        "provenance": [
            "pack species.ndjson rows carry per-image credit, licence, sourceUrl and licenceUrl",
            "data/media/commons-species-images-2026-11-27.jsonl records Commons/Wikidata identity evidence and source hashes",
            "data/media/inat-species-images-2026-11-27.jsonl records iNaturalist exact-name research-grade identity evidence and source hashes",
            "data/media/commons-category-species-images-2026-11-27.jsonl records exact Commons category identity evidence and source hashes",
            "data/media/inat-synonym-species-images-2026-11-27.jsonl records manually review-flagged synonym-mediated iNaturalist identity evidence",
            "data/media/gbif-species-images-2026-11-27.jsonl records GBIF occurrence-media identity, taxonomy, licence and source hashes",
        ],
        "objectCount": len(objects),
        "totalBytes": sum(obj["bytes"] for obj in objects),
        "rollout": {
            "approvalRequired": "production R2 upload is staging only after explicit owner/coordinator release approval",
            "upload": "npm run upload:media",
            "verify": "python3 scripts/check_pack_media.py --probe-base https://spidex-app.pages.dev --new-since <base-sha>; use --probe-hash for final validation",
            "rollback": "revert pack JSON/NDJSON deployment; additive immutable media objects may remain unused, and corrections use new content-hashed names",
            "atomicBoundary": "do not deploy pack data until every newly referenced object probe passes",
        },
        "objects": objects,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)
    return []


def structural_errors(scan: dict[str, dict], tracked: set[str], objects: dict[tuple[str, str], dict]) -> tuple[list[str], dict]:
    errors: list[str] = []
    report = {}
    for pack in sorted(scan):
        counts = {"tracked": 0, "hosted": 0, "missing": 0, "localHashVerified": 0}
        for rel in sorted(scan[pack].get("invalidRefs") or []):
            errors.append(f"{pack}: unsafe or non-pack media reference {rel!r}")
        for rel in sorted(scan[pack]["refs"]):
            public_path = f"public/packs/{pack}/{rel}"
            if public_path in tracked:
                counts["tracked"] += 1
                continue
            obj = objects.get((pack, rel))
            if not obj:
                counts["missing"] += 1
                errors.append(f"{pack}/{rel}: neither tracked in the release artifact nor documented in {MEDIA_MANIFEST.relative_to(ROOT)}")
                continue
            counts["hosted"] += 1
            local = PACKS_DIR / pack / rel
            if local.exists():
                digest, size = sha256_file(local)
                if digest != obj.get("sha256") or size != obj.get("bytes"):
                    errors.append(f"{pack}/{rel}: local bytes do not match hosted media manifest")
                else:
                    counts["localHashVerified"] += 1
        report[pack] = {**counts, **{k: scan[pack][k] for k in ("speciesRows", "speciesSpecificRows")}}
    return errors, report


def probe_url(base: str, pack: str, rel: str, obj: dict, verify_hash: bool, timeout: int = 30) -> str | None:
    quoted = urllib.parse.quote(rel, safe="/")
    url = f"{base.rstrip('/')}/packs/{urllib.parse.quote(pack, safe='')}/{quoted}"
    method = "GET" if verify_hash else "HEAD"
    try:
        req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as res:
            ctype = (res.headers.get("content-type") or "").split(";", 1)[0].lower()
            if res.status != 200:
                return f"{pack}/{rel}: media route returned HTTP {res.status}"
            if not (ctype.startswith("image/") or ctype.startswith("audio/")):
                return f"{pack}/{rel}: media route returned {ctype or 'no content-type'}"
            length = res.headers.get("content-length")
            if length and int(length) != obj["bytes"]:
                return f"{pack}/{rel}: route length {length} != manifest {obj['bytes']}"
            if verify_hash:
                body = res.read()
                if hashlib.sha256(body).hexdigest() != obj["sha256"]:
                    return f"{pack}/{rel}: route sha256 does not match manifest"
                if len(body) != obj["bytes"]:
                    return f"{pack}/{rel}: route bytes {len(body)} != manifest {obj['bytes']}"
    except urllib.error.HTTPError as exc:
        return f"{pack}/{rel}: media route returned HTTP {exc.code}"
    except Exception as exc:
        return f"{pack}/{rel}: media route probe failed: {str(exc)[:120]}"
    return None


def probe_objects(base: str, refs: list[tuple[str, str]], objects: dict[tuple[str, str], dict], verify_hash: bool, workers: int = 16) -> tuple[list[str], int]:
    errors: list[str] = []
    probed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(probe_url, base, pack, rel, objects[(pack, rel)], verify_hash): (pack, rel)
            for pack, rel in refs if (pack, rel) in objects
        }
        for future in concurrent.futures.as_completed(futures):
            probed += 1
            error = future.result()
            if error:
                errors.append(error)
    return errors, probed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true", help="hash local untracked referenced media and rewrite the hosted manifest")
    parser.add_argument("--manifest", default=str(MEDIA_MANIFEST), help="hosted media manifest path")
    parser.add_argument("--probe-base", help="verify hosted objects through this /packs media origin")
    parser.add_argument("--probe-hash", action="store_true", help="GET and hash hosted objects instead of HEAD-only availability checks")
    parser.add_argument("--new-since", help="probe only refs added since this git revision; structural checks still cover all refs")
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()

    scan = scan_worktree()
    tracked = tracked_pack_files()
    manifest_path = Path(args.manifest)
    if args.write_manifest:
        errors = write_media_manifest(scan, tracked, manifest_path)
        if errors:
            for error in errors[:30]:
                print(f"media manifest: {error}", file=sys.stderr)
            return 1
        print(f"media manifest: wrote {manifest_path.relative_to(ROOT)}")

    objects, manifest_errors, _raw = load_media_manifest(manifest_path)
    errors, report = structural_errors(scan, tracked, objects)
    errors = manifest_errors + errors

    total_refs = sum(len(scan[pack]["refs"]) for pack in scan)
    total_specific = sum(scan[pack]["speciesSpecificRows"] for pack in scan)
    total_rows = sum(scan[pack]["speciesRows"] for pack in scan)
    print(json.dumps({
        "packs": report,
        "totals": {
            "speciesRows": total_rows,
            "speciesSpecificRows": total_specific,
            "uniqueReferencedPathsPerPack": total_refs,
            "hostedManifestObjects": len(objects),
        },
    }, indent=2, sort_keys=True))

    probe_refs: list[tuple[str, str]] = []
    if args.probe_base:
        current = {(pack, rel) for pack in scan for rel in scan[pack]["refs"]}
        if args.new_since:
            before = refs_at_revision(args.new_since, sorted(scan))
            probe_refs = sorted((pack, rel) for pack, rel in current - before if (pack, rel) in objects)
            print(f"media route probe: {len(probe_refs)} newly referenced hosted objects since {args.new_since}")
        else:
            probe_refs = sorted((pack, rel) for pack, rel in current if (pack, rel) in objects)
            print(f"media route probe: {len(probe_refs)} hosted objects")
        probe_errors, probed = probe_objects(args.probe_base, probe_refs, objects, args.probe_hash, args.workers)
        errors.extend(probe_errors)
        print(f"media route probe: {probed} checked, {len(probe_errors)} unavailable/mismatched")

    if errors:
        print(f"pack media gate errors: {len(errors)}", file=sys.stderr)
        for error in errors[:30]:
            print(error, file=sys.stderr)
        if len(errors) > 30:
            print(f"... {len(errors) - 30} more", file=sys.stderr)
        return 1
    print("pack media gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
