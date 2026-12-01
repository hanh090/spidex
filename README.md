<div align="center">

<img src="design/spidex-logo.png" width="120" alt="Spidex logo" />

# Spidex

**A field guide for the places with no signal.**

An open catalogue of species packs — any taxon, any region, authored by
anyone — with species accounts, identification keys, and voice recordings
that live entirely on your phone.

[![CI](https://github.com/hanh090/spidex/actions/workflows/ci.yml/badge.svg)](https://github.com/hanh090/spidex/actions/workflows/ci.yml)
[![Live](https://img.shields.io/badge/live-spidex--app.pages.dev-b8232c)](https://spidex-app.pages.dev)
[![PWA](https://img.shields.io/badge/PWA-offline--first-5b8a3c)](https://spidex-app.pages.dev)

**[Open the app →](https://spidex-app.pages.dev)**

</div>

---

Field guides fail where they're needed most: deep in a national park, on a
boat, at 3am with no bars. Spidex is a species index designed the other way
around — a checklist downloads once, then its species accounts and plates
can be browsed without connectivity. Bird recordings still stream online.

<div align="center">

| | |
|---|---|
| ![Onboarding — pick a checklist](docs/readme/01-home.png) | ![Pack library — regional checklists](docs/readme/03-library.png) |
| *Download a checklist for offline species and plates.* | *Regional checklists are previews while content review continues.* |

</div>

## What it does

- **Explore** — a browsable specimen catalogue with every plate credited and
  licensed; the built-in preview packs cover Vietnam and Thailand, and the
  catalogue is open to community packs for any species, any region
- **Identify** — trait-based keys that narrow a sighting to a species, built
  for wet and gloved hands: oversized touch targets, sun-readable and
  red-shifted night themes
- **Voice** — bird calls stream from [xeno-canto](https://xeno-canto.org) with
  full recordist and licence attribution
- **Sightings** — a personal field log with photos, GPS and a life list,
  stored locally; exportable to CSV/GeoJSON
- **Packs** — species packs install to IndexedDB and stay usable offline; the
  catalogue is served remotely so new packs ship without an app release
- **Open platform** — any signed-in user can publish a pack from `/contribute`
  (files stream to R2, an admin review flips it live); see
  [docs/authoring-packs.md](docs/authoring-packs.md)
- **Admin** — a D1-backed console for the pack catalogue, resources and users
  on its own domain (`spidex-admin` Pages project), gated by signed sessions
  and an admin allowlist; the public app serves no admin surface at all
- **i18n** — English · Tiếng Việt · Deutsch

## Stack

| Layer | Tech |
|---|---|
| App | React 18 · TypeScript · Vite · `vite-plugin-pwa` |
| Storage | Dexie (IndexedDB) · service-worker image cache |
| Hosting | Cloudflare Pages + Pages Functions + D1 |
| Auth | WorkOS AuthKit · HMAC-signed session cookies |
| Data | Zod-validated pack manifests · Python content pipeline |
| Tests | Vitest + fake-indexeddb |

## Quick start

```bash
nvm use               # Node 22 (see .nvmrc), same as CI
npm ci
cp .env.example .env   # optional: WorkOS keys for sign-in, ADMIN_EMAILS for /admin
npm run dev            # http://localhost:5173
```

Guest mode needs no keys. The two fixture packs (Birds and Butterflies
`(fixture)`) install from the checkout; the real packs' media is fetched from
the deployed site (`SPIDEX_MEDIA_ORIGIN`, `off` to disable).

```bash
npm test               # vitest
npm run typecheck      # tsc -b --noEmit
npm run build          # → dist/
```

## How it's put together

[![Spidex architecture](docs/architecture.png)](docs/architecture.html)

*Click through for the interactive version — pan, zoom and trace each
relationship. Spec lives in `docs/architecture.archify.json`.*

```
src/            screens, features, data layer, i18n, ui primitives
functions/      Pages Functions — auth, /api/admin/*, pack index filter
public/packs/   species packs (ndjson + plates), catalogue index.json
data/           source checklists, fetched voices, manifests
scripts/        content pipeline (Python): checklists → packs → voices
migrations/     D1 schema for the admin store
```

**Offline contract.** Online, the library lists every pack in
`packs/index.json`; a pack becomes usable when downloaded, and offline the
library shows only what's installed. Removing a pack never removes your
sightings.

**Bird voices.** `scripts/fetch_bird_voices.py` pulls CC-licensed recordings
from the xeno-canto API into `data/voices/`, keeping only commercial-safe
licences (CC BY, BY-SA, BY-ND, CC0 — NC is excluded so that any pack, including
an author-priced one, can be distributed), then `apply_voices_to_pack.py` merges `sounds[]` into a pack's
`species.ndjson`. Audio streams at playback — packs stay small.

## Deploy

Merges to `master` deploy to two Cloudflare Pages projects via
`.github/workflows/ci.yml` (secrets: `CLOUDFLARE_API_TOKEN`,
`CLOUDFLARE_ACCOUNT_ID`; the job is skipped while they are unset):

- `spidex-app` — the public app, from `dist/`
- `spidex-admin` — the admin console, from `dist-admin/` (built with
  `vite --mode admin`; `ADMIN_HOST=spidex-admin.pages.dev` on `spidex-app`
  makes `/api/admin/*` a 404 off the admin domain)

Manual deploy: `npm run build && npm run deploy` (public) and
`npm run build:admin && npm run deploy:admin` (admin).

**Pack media is not in git.** Photos, plates and the Singapore pack (~1.1 GB)
live in the `spidex-packs` R2 bucket under `bundled/<packId>/…` and are served
by `functions/packs/[[path]].ts`; only git-tracked public files are copied into
the output, so every deploy is the same size. After adding or changing media locally, hash it into the committed staging
manifest and dry-run the uploader. Production upload is a release action, not a
content-edit shortcut; the full atomic procedure is in
[docs/guide-image-media-rollout.md](docs/guide-image-media-rollout.md):

```bash
python3 scripts/check_pack_media.py --write-manifest
node scripts/upload-pack-media.mjs --dry-run
CLOUDFLARE_ACCOUNT_ID=<account> npm run upload:media   # only after release approval
```

Media is immutable: rename a file when its content changes, because clients
only fetch URLs they do not already hold. The uploader uploads only objects
documented in `data/media/pack-media-release.json`, verifies their local
sha256 before any network write, and refuses to overwrite an existing object
with different bytes unless you pass `-- --force`.

One-time setup:

```bash
wrangler r2 bucket create spidex-packs     # R2 enabled on the account first
wrangler d1 create spidex-admin            # put its id in wrangler.toml
for f in migrations/*.sql; do               # every migration, in order
  wrangler d1 execute spidex-admin --remote --file="$f"
done
wrangler pages project create spidex-app --production-branch=main
```

Commands that talk to Cloudflare need `CLOUDFLARE_ACCOUNT_ID` set to the
account that owns these resources. Back up the database before applying a new
migration: `wrangler d1 export spidex-admin --remote --output backups/d1/<date>.sql`.

## License

Spidex is free and open source under the
[GNU Affero General Public License v3.0](LICENSE) or later. If you run a
modified version as a network service, you must offer its source to its users.

The licence covers the code. Pack content has separate, per-item licence
metadata and credits shown in the app. Some Thailand image entries are marked
CC BY-NC or CC BY-NC-SA; their permissions and attribution need review before
any claim that all pack media can be used commercially. The pack-level licence
describes compiled content and does not override an image or recording licence.

## Acknowledgements

Recordings © their recordists, via [xeno-canto](https://xeno-canto.org) —
each carries its own Creative Commons licence, shown in-app. Specimen plates
and pack photography are credited per image inside each pack manifest.
