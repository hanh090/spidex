#!/usr/bin/env python3
"""Reproduce the fresh-checkout pack-media delivery boundary.

The clone contains only committed files: ignored raster derivatives are absent.
The structural media manifest must still account for every reference, the build
must not secretly copy ignored media into dist, and --require-live probes the
real production /packs media route. A nonzero live result means the release is
correctly blocked until the approved R2 upload happens.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION = "https://spidex-app.pages.dev"
PACKS = ("bird-vn", "butterfly-vn", "bird-th", "butterfly-th")


def run(cmd, cwd, timeout=None):
    return subprocess.run(cmd, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)


def head_status(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "SpidexFieldGuide/2.0 fresh-checkout-check"})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return res.status, int(res.headers.get("content-length") or 0)
    except urllib.error.HTTPError as exc:
        return exc.code, 0
    except Exception:
        return 0, 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--require-live", action="store_true", help="fail unless one staged object per public pack is live in production")
    args = parser.parse_args()

    branch = run(["git", "branch", "--show-current"], ROOT).stdout.strip() or "HEAD"
    tmp = Path(tempfile.mkdtemp(prefix="spidex-fresh-media-"))
    repo = tmp / "repo"
    result = {"checkout": str(repo), "branch": branch}
    try:
        clone = run(["git", "clone", "--quiet", "--depth", "1", "--branch", branch, str(ROOT), str(repo)], ROOT, timeout=120)
        result["clone"] = clone.returncode
        if clone.returncode:
            result["cloneOutput"] = clone.stdout[-1000:]
            print(json.dumps(result, indent=2, sort_keys=True))
            return 1
        tracked_webp = sorted(str(p.relative_to(repo)) for p in repo.glob("public/packs/*/img/*.webp"))
        result["freshCheckoutWebpCount"] = len(tracked_webp)
        result["freshCheckoutWebpExamples"] = tracked_webp[:5]

        structural = run([sys.executable, "scripts/check_pack_media.py"], repo, timeout=120)
        result["structuralGate"] = {"exit": structural.returncode, "tail": structural.stdout.strip().splitlines()[-4:]}
        if structural.returncode:
            print(json.dumps(result, indent=2, sort_keys=True))
            return 1

        if not args.skip_build:
            install = run(["npm", "ci"], repo, timeout=300)
            result["npmCi"] = install.returncode
            if install.returncode:
                result["npmCiOutput"] = install.stdout[-1000:]
                print(json.dumps(result, indent=2, sort_keys=True))
                return 1
            build = run(["npm", "run", "build"], repo, timeout=300)
            result["build"] = {"exit": build.returncode, "tail": build.stdout.strip().splitlines()[-4:]}
            if build.returncode:
                print(json.dumps(result, indent=2, sort_keys=True))
                return 1
            result["distWebpCount"] = len(list(repo.glob("dist/packs/*/img/*.webp")))

        manifest = json.loads((repo / "data/media/pack-media-release.json").read_text())
        probes = []
        objects_by_ref = {(o["pack"], o["path"]): o for o in manifest["objects"]}
        for pack in PACKS:
            rows = [json.loads(line) for line in (repo / "public/packs" / pack / "species.ndjson").read_text().splitlines() if line.strip()]
            row = next((r for r in rows if any("archetype" not in im.get("thumbUrl", "") for im in r.get("images", []))), None)
            rel = row["images"][0]["thumbUrl"] if row else None
            obj = objects_by_ref.get((pack, rel)) if rel else None
            if not obj:
                probes.append({"pack": pack, "error": "first installed species image is not in the staged manifest"})
                continue
            url = f"{PRODUCTION}/packs/{urllib.parse.quote(pack)}/{urllib.parse.quote(obj['path'], safe='/')}"
            status, length = head_status(url)
            probes.append({"pack": pack, "species": row["sciName"], "path": obj["path"], "status": status, "contentLength": length, "expectedBytes": obj["bytes"]})
        result["productionMediaProbes"] = probes
        live_ok = all(p.get("status") == 200 and p.get("contentLength") == p.get("expectedBytes") for p in probes)
        result["liveMediaAvailable"] = live_ok
        print(json.dumps(result, indent=2, sort_keys=True))
        if args.require_live and not live_ok:
            return 1
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
