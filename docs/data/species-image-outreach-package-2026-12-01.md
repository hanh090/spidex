# Species-image permission outreach package — owner review copy

Date: 2026-12-01  
Branch/workspace: `hanh090/guide-species-images`, Spidex `guide-content-sources`  
Status: **research package only — nobody has been contacted**

This package operationalizes owner item 81, “Seek permissions”. It does not grant or infer any rights. Public visibility of a photograph, a museum database record, or an institutional website is not permission.

## Artifact inventory

| Artifact | Purpose |
|---|---|
| `species-image-contact-matrix-2026-12-01.csv` | Prioritized recipient/source matrix with public contact paths, relevance, coverage, rights status, confidence, and evidence links. |
| `species-image-species-contact-map-2026-12-01.csv` | Row-level species-to-contact mapping: pack, row ID, scientific name, blocker, recipient, exact source/observation/account URL, recommended batch, confidence, and notes. |
| `species-image-permission-request-template-2026-12-01.md` | Draft image-permission request covering redistribution, offline download, thumbnails/derivatives, attribution, and possible commercial use. |
| `species-image-taxonomy-review-request-template-2026-12-01.md` | Separate expert taxonomy-review request. |
| `species-image-licence-fields-2026-12-01.csv` | Exact licence, attribution, provenance, permission, and evidence fields to capture for every affirmative response. |
| `species-image-outreach-response-tracker-2026-12-01.csv` | Response-tracking template; all rows remain `not sent` and `owner_approved_recipient=NO`. |
| `species-image-outreach-batch-plan-2026-12-01.md` | Recommended sequence, batching, fallback logic, and operational cadence. |
| `../../data/media/inat-closed-license-contact-scan-2026-12-01.json` | Complete exact-name scan of 362 unresolved names against research-grade iNaturalist observations; no photos downloaded. |
| `../../data/media/yutaka-indochina-coverage-scan-2026-12-01.json` | Species-account and visible-photo scan for Yutaka Inayoshi’s Indo-China checklist. |
| `../../data/media/thaibutterflies-coverage-scan-2026-12-01.json` | Exact unresolved-name matches in the ThaiButterflies species atlas. |
| `../../data/media/naturalis-open-media-scan-2026-12-01.json` | Naturalis exact-name open-media scan. |
| `../../data/media/remaining-species-assets-owner-packet-2026-11-27.md` | Source owner packet and unresolved/provisional row list; remains authoritative. |

## Starting gap

The owner packet has **395 placeholder rows / 362 unique names**:

- 76 rows: taxonomic ambiguity;
- 89 rows: licence/attribution barrier;
- 230 rows: missing usable exact source;
- plus 20 provisional synonym-mediated staged images needing expert confirmation.

Pack split: 294 `butterfly-vn`, 57 `butterfly-th`, 37 `bird-th`, 7 `bird-vn`.

## Main research findings

### 1. Taxonomy review must come first

A large part of the apparent butterfly gap may be checklist/content error rather than missing photography:

- 39 obvious Palearctic/biogeographic outlier rows in `butterfly-vn`: 31 `Polyommatus`, 5 `Hyponephele`, 2 `Pyrgus`, 1 `Pseudochazara`. Many are Turkish/Central Asian taxa in the scan results.
- Additional ambiguous genera/combinations and subspecies-only matches need expert treatment.
- Seven unresolved bird rows are explicit hybrids, including `Acridotheres` and `Pycnonotus` crosses; the guide needs an editorial decision before photography.
- The 20 synonym-mediated staged images cannot be called verified until an expert confirms the taxonomic relationship.

Recommended expert path: C02 Alexander L. Monastyrskii and/or C03 Vu Van Lien / VNMN for butterflies; C07 BCST for Thai birds; C08 BirdLife/Vietnam routing for Vietnam birds. C04 Vietnam–Russia Tropical Centre is a routing fallback if direct expert contact fails.

### 2. Yutaka Inayoshi is the largest potential butterfly source, but permission is complex

Public archive: <https://yutaka.it-n.jp/>  
Public contact path: the homepage “Send E-Mail” mailto, resolving to `i_yutaka@mwb.biglobe.ne.jp`.

Scan results:

- exact species/trinomial account matches: **193 rows / 167 unique unresolved names**;
- exact accounts with visible photo images parsed: **122 rows / 104 unique names**;
- photo-covered row split: 96 `butterfly-vn`, 26 `butterfly-th`;
- blocker split for photo-covered rows: 69 missing-source, 32 taxonomic-ambiguity, 21 licence/attribution.

Rights status: the homepage states copyright/all rights reserved. Matched pages also show mixed photo credits. In the 167-account scan, parsed credit holders included K.Saito, H.Onodera, A.Giudici, S.Atdhabhan, S.Sophonviwatkul, K.Phongpiyamit, K.Yano, T.Aoyama and others. Therefore Inayoshi may be the best first contact and rights-chain guide, but he cannot automatically speak for every photo.

### 3. Bird archive path is credible but not asset-mapped yet

Cornell’s Macaulay Library now hosts the Oriental Bird Images collection, described as over 180,000 Asian bird photos. Commercial use is explicitly handled through the media-request process.

Potential maximum: **37 non-hybrid unresolved bird rows / 35 unique non-hybrid names**. Exact asset IDs have not been selected, so this is credible archive potential, not verified per-species coverage.

Public paths:

- media request guidance: <https://support.ebird.org/en/support/solutions/articles/48001064551-using-and-requesting-media>
- collection context: <https://www.macaulaylibrary.org/oriental-bird-images/>
- contact: `macaulaylibrary@cornell.edu`

### 4. Direct observer permissions can fill a smaller but valuable butterfly set

A complete scan of all 362 unresolved names against research-grade iNaturalist observations found no additional **strict exact-binomial** open photos usable by the existing pipeline. It did find exact candidate observations whose licences are currently closed for this use, mainly CC BY-NC or unstated.

Best small recipient set, with overlapping coverage:

| Observer | Maximum rows/species | Notes |
|---|---:|---|
| C11 Les Day (`lesday`) | 24 rows / 16 species | Strong Thailand butterfly fit; profile showed last activity in 2022, so response likelihood lower. |
| C12 SL Liew (`sl_liew`) | 20 rows / 15 species | Current/public profile; mostly Peninsular Malaysia locations; best first direct observer. |
| C13 `the_mahadev` | 17 rows / 13 species | Backup/overlap; scan licences mostly unstated, requiring explicit permission. |
| C14 `dilophobia` | 19 rows / 13 species | Backup/overlap; adds species such as `Halpe flava`, `Isma guttulifera`, `Pyroneura helena`, `Arhopala paralea`. |

Four-person union: **47 rows / 34 species** (26 `butterfly-vn`, 21 `butterfly-th`), not the arithmetic sum. Les Day + SL Liew alone cover **38 rows / 27 species**.

Use only the public iNaturalist profile/message mechanism after owner approval; do not scrape or use private details. Exact observation URLs are in the species-contact map.

Important scan caveat: the few CC-BY observations were not direct acquisitions under the existing strict pipeline. They were either a different hybrid combination (`Anas platyrhynchos × poecilorhyncha × Mareca sibilatrix`) or subspecies-level observations (`Capila hainana hainana`, `Hasora proxissima siamica`). They require expert/owner confirmation before any use.

### 5. ThaiButterflies is a useful fallback, not the first ask

Antonio Giudici’s atlas has exact matches for **27 rows / 21 species**, mostly overlapping Inayoshi coverage. Public contact page: <https://thaibutterflies.com/contact/>. The site credits multiple photographers, so the owner should ask for rights-holder identification rather than assume one person can license all atlas images.

### 6. Museum/open-archive scan produced no safe image additions

Naturalis multimedia metadata is genuinely image-level and the exact scan found CC0 1.0 hits for 16 unresolved names. However, visual spot-checks of leading candidates showed mostly specimen labels, empty unit trays, or poor/fragmentary Lepidoptera preparations. Bird hits were whole study skins but not normal field-comparison views. **No images were added.**

A conservative fallback remains Harvard MCZ: exact-target closed specimen media for **18 rows / 17 species**, but indexed media are CC BY-NC-SA, commercial use requires advance permission, terms may be one-time/fee-based, and specimen suitability is uncertain.

## What the owner can concretely approve next

1. **Approve taxonomy recipients and text** for Batch A1: C02/C03 butterflies, C07 Thai birds, C08 Vietnam birds. This is the highest-value next action because it may delete or correct rows before rights holders are approached.
2. **Approve the Inayoshi permission recipient and text** in principle, but send only after the taxonomy-filtered species list is ready. Maximum pre-filter potential: 122 rows / 104 photo-visible names.
3. **Approve the Cornell/Macaulay archive request** for non-hybrid birds, understanding exact assets and terms are not yet known.
4. **Approve a limited direct-observer batch** after archive results: start with SL Liew, then only the minimum additional observers needed for uncovered species.
5. **Defer ThaiButterflies, MCZ, and Turkish/Palaearctic observer requests** unless taxonomy review confirms those rows should exist or higher-priority sources fail.

No approval should be treated as permission to use an image until the exact fields in `species-image-licence-fields-2026-12-01.csv` are captured and archived.

## Likely coverage by batch (maximums before expert pruning)

| Batch | Maximum potential | Confidence |
|---|---:|---|
| A1 taxonomy review | all 76 ambiguity rows + 20 provisional synonym rows + obvious outliers/hybrids | High relevance; may reduce rather than fill gaps |
| B1 Inayoshi permission | 122 rows / 104 names with visible photos; 193 rows / 167 names account-level | High source relevance; permission/rights-chain uncertain |
| B2 Cornell bird archive | 37 rows / 35 unique non-hybrid bird names | High institutional credibility; exact assets unverified |
| B3 four direct observers | 47 rows / 34 species union, heavily overlapping | Medium; licence changes/direct grants uncertain |
| B4 ThaiButterflies | 27 rows / 21 species, mostly overlap | Medium; mixed contributor rights |
| B5 MCZ | 18 rows / 17 species | Low editorial fit; permission/fee/suitability uncertain |

These categories overlap. They must not be added as if independent.

## Limitations and risks

- No outreach has been sent; no permission exists yet.
- No exact asset selection has been made inside Macaulay/OBI.
- Inayoshi coverage is potential coverage only; several accounts are trinomial or mixed-credit and require per-image confirmation.
- Naturalis CC0 metadata was verified at multimedia-object level, but visual/editorial suitability failed or remains uncertain.
- iNaturalist observer coverage often comes from Malaysia/Singapore rather than Vietnam/Thailand; that does not invalidate species identity, but provenance should be shown accurately.
- Several observer profile activity levels are unknown; Les Day appears inactive since 2022.
- Contacting too many photographers about the same species would waste goodwill; choose the minimum subset after taxonomy answers.
- Existing staged images remain local only. Nothing in this package pushes the branch, uploads to R2, or deploys the packs.
