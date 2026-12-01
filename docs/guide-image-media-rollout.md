# Pack image media delivery and rollout plan (2026-11-27)

## Decision

Use the existing R2 media lane; do **not** commit the compressed species photos to git.

Reasons:

- The repository already treats `public/packs/*/img/*` raster media as release objects rather than source code; only archetype/placeholder SVGs and tiny fixtures are tracked.
- The Commons/iNaturalist image tranche is roughly two hundred megabytes of compressed derivatives across the four packs, and every future correction must add new immutable bytes rather than replace them.
- Clients cache pack media by URL. R2 object immutability plus content-hashed filenames is the safety mechanism; git is not the delivery mechanism in production.
- Cloudflare Pages serves git-tracked pack JSON/NDJSON, while `/packs/<pack>/<path>` falls through to the `spidex-packs` R2 bucket for ignored media.

## Definitions used in release reports

- **Candidate coverage**: a species row has a rights-cleared source image in the acquisition manifests. **Strict verified coverage** is the exact-name subset; synonym-mediated rows remain **provisional** while `taxonomyReview.manualReviewRequired` is true.
- **Staged coverage**: the candidate's compressed derivative exists locally, is referenced by pack data, and is hash-documented in `data/media/pack-media-release.json`.
- **Delivered/live coverage**: the staged object is actually available from the production `/packs/<pack>/<path>` media route with the documented length/hash. Only live coverage may be claimed as shipping to users.

## Current staged tranche (2026-11-27)

- Staged candidate coverage: 4,608/5,003 rows (92.1%), split into 4,588 strict exact-name verified rows and 20 provisional synonym-review rows: `bird-vn` 955/962 (99.3%), `butterfly-vn` 1,135/1,429 (79.4%), `bird-th` 1,456/1,493 (97.5%), `butterfly-th` 1,062/1,119 (94.9%).
- Staged hosted objects: 4,608 immutable WebP derivatives, 194,907,288 bytes (185.9 MiB), all sha256-documented in `data/media/pack-media-release.json`.
- Delivered/live coverage before the approved upload: 0 of those staged objects are expected to resolve; exact probe output must be recorded with the release report. This is why the pack-data change remains unmergeable until the upload/probe step.
- Unresolved rows: 395 archetype placeholders / 362 unique scientific names, quantified with machine-readable per-row reasons in `data/media/unresolved-species-images-2026-11-27.json` and grouped for owner action in `data/media/remaining-species-assets-owner-packet-2026-11-27.md`. Most have no exact open research-grade photo, no exact Commons category/file, no usable exact GBIF taxonomy, taxonomically ambiguous evidence, or no occurrence media with an image-level open licence. GBIF register/catalogue/label/card/specimen-fragment media are explicitly rejected as non-organism evidence.

## Pipeline artifact contract

1. `data/media/commons-species-images-2026-11-27.jsonl` records Wikidata/Commons exact-name identity, source page, author, licence, source hash, retrieval date, and rejection reasons.
2. `data/media/commons-category-species-images-2026-11-27.jsonl` records exact scientific-name Commons category evidence. Multi-taxon plates/files, conflicting Latin file titles, sonograms, maps, unclear attribution, NC/ND, tiny and blurred media are rejected.
3. `data/media/inat-species-images-2026-11-27.jsonl` records exact-name research-grade iNaturalist evidence. `data/media/inat-synonym-species-images-2026-11-27.jsonl` records only same-rank orthographic or same-epithet synonym mappings, with GBIF dataset evidence and mandatory manual-review flags.
4. `data/media/gbif-species-images-2026-11-27.jsonl` records exact GBIF species-concept occurrence media; the media object itself must carry an open licence plus creator/rights-holder metadata, occurrences are filtered against the exact target species key/rank, and reviewed non-organism media (catalogue/register pages, labels, drawers, specimen fragments) are rejected. The GBIF image-cache URL is only a download transport; licence/creator evidence remains the publisher media metadata.
5. `scripts/acquire_commons_species_images.py --apply --write` uses ImageMagick (`magick`) to create compressed immutable 640px WebP derivatives under ignored `public/packs/*/img/` paths and rewrites only rows whose evidence passes.
6. `python3 scripts/check_species_images.py --verify-local-media` fails on missing/incorrect rights evidence, missing local derivative files, or derivative hash mismatches.
7. `python3 scripts/check_pack_media.py --write-manifest` hashes every untracked referenced media file and rewrites `data/media/pack-media-release.json`. That manifest is committed and is the durable staging artifact.
8. `python3 scripts/check_pack_media.py` is structural: every media reference must either be git-tracked or documented in the hosted-media manifest. CI runs it.
9. CI additionally probes production `/packs/...` for newly referenced hosted objects. Until the R2 upload is approved and completed, that probe is expected to fail; the PR must not merge in that state.
10. `node scripts/upload-pack-media.mjs --dry-run` validates local bytes against the manifest without network or credentials.
11. `python3 scripts/check_fresh_checkout_media.py` reproduces the committed-file boundary in a fresh local clone, builds it, and probes one staged production object per pack. `--require-live` must pass before release; before the approved upload it is expected to report staged-but-not-live media.

## Atomic rollout procedure after owner/coordinator approval

Do not run the upload before explicit release approval.

1. Confirm the exact release commit and base SHA. Re-run:
   - `python3 scripts/check_species_images.py --verify-local-media`
   - `python3 scripts/check_pack_release.py`
   - `python3 scripts/check_pack_media.py`
   - `node scripts/upload-pack-media.mjs --dry-run`
2. Upload only documented objects with `CLOUDFLARE_ACCOUNT_ID` supplied through the normal secret path: `npm run upload:media`. The uploader refuses to overwrite different bytes, verifies existing identical objects, and writes `data/media/pack-media-upload-receipt.json` with per-object success/failure and no credentials.
3. Treat any failed object as blocking. Either fix and re-run, or do not deploy the pack-data change.
4. Verify production media availability before deploying Pages data:
   `python3 scripts/check_pack_media.py --probe-base https://spidex-app.pages.dev --new-since <base-sha>`
   For final release validation, use `--probe-hash` on the new objects when bandwidth is acceptable.
5. Only after the probe passes, deploy the Pages pack JSON/NDJSON change through the normal release process. A fresh install then downloads pack data whose image URLs resolve.
6. Verify one installed pack offline per taxon/region: grid thumbnail, species detail, fullscreen image, attribution link, licence link, and airplane-mode reload.

## Rollback and failure handling

- Roll back pack JSON/NDJSON/Pages deployment to the previous version if the media rollout is incomplete or a systemic problem appears. Because media objects are additive and immutable, unused new objects can simply remain in R2; no destructive deletion is required.
- Never overwrite a bad object under the same name. Corrected media must receive a new content-hashed filename, a new manifest entry, and a new pack-row reference.
- If only some objects fail, do not partially deploy pack data. The release is atomic at the pack-data/media-route boundary even though object upload itself is incremental and resumable.
- Keep `pack-media-release.json` and the post-upload receipt as audit evidence linking every delivered byte to species/source/licence metadata.
