# Species-content source and rights matrix (2026-11-27)

This matrix records what was actually reusable for the audited preview packs. It separates **structured facts** (names, measurements, month presence, hostplant associations) from copyrighted expression (descriptive prose, photographs and artwork). A permissive data licence does not license a source book's prose or plates, and a downloadable image is not evidence of derivative rights.

## Adopted in this branch

| Source | Rights verified | Reuse here | Attribution / redistribution / derivatives | Main limits |
| --- | --- | --- | --- | --- |
| [LepTraits 1.0](https://doi.org/10.6084/m9.figshare.19874602.v1), Shirey et al. 2022 | Figshare metadata: **CC0 1.0** | Exact scientific-name matches. Wingspan ranges, controlled habitat-affinity categories, hostplant families; exact record rows for regional month presence. | Public-domain dedication. Redistribution and derivatives are permitted; the dataset and paper are still cited. | Consensus rows are global, not proof of Thailand/Vietnam seasonal timing. Month rows are sparse and many records omit names. Voltinism codes and prose field-guide content are not copied. |
| [HOSTS — a Database of the World's Lepidopteran Hostplants](https://data.nhm.ac.uk/dataset/hosts), Natural History Museum 2023 | Dataset page/metadata: **CC0 1.0** | Exact insect-binomial matches for caterpillar hostplant names. Rows marked `Lab Rearing` are excluded. | Public-domain dedication. Redistribution and derivatives are permitted; citation retained. | Archival dataset, no longer updated; plant taxonomy and old literature records need review. Exact-name matching misses synonyms. It is not adult nectar/feeding data. |
| [AVONET](https://doi.org/10.6084/m9.figshare.16586228.v7), Tobias et al. 2022 | Figshare metadata and paper: **CC BY 4.0** | Exact BirdLife scientific-name matches for species-average mass/wing/culmen, habitat, habitat density and migration category. | Attribution required and present in pack provenance/manifests. Derivatives and redistribution are permitted. | BirdLife taxonomy does not match every checklist name. Measurements are species averages, not visual field marks. Migration category is not a Thailand month calendar. |
| [GBIF Backbone](https://www.gbif.org/dataset/d7dddbf4-2cf0-4f39-9b2a-bb099caae36c) | Dataset: **CC BY 4.0** | Already used only for the committed strict family-match snapshot. | Attribution and usage keys retained. | Backbone matching is taxonomic interpretation, not expert validation. Occurrence data are separately licensed and are not used here for seasonality. |
| Wikimedia Commons images | File-level CC0/public domain/CC BY/CC BY-SA metadata; NC/ND/unknown/GPL/GFDL/FAL and missing-author files rejected | Exact pack scientific name through Wikidata P225 and curated P18; compressed derivative photos | Photographer/author, file page, licence variant and licence URL carried in image rows and provenance; SA images remain under SA | P18 curation is not expert review; some species lack items/images, and synonym/split conflicts are withheld. |
| iNaturalist photos | Per-photo CC0, CC BY 4.0 or CC BY-SA 4.0 only; NC/ND/all-rights-reserved/unknown rejected | Exact-name research-grade species/hybrid observations as fallback photos | Photographer/uploader attribution, observation and photo IDs, licence URL and retrieval date carried in image rows and provenance | Community identification is not expert proof; synonyms are not silently substituted and regional forms are only preferred when pack-specific place evidence exists. |

## Investigated but not adopted as content sources

| Source | Rights position | Why not used now |
| --- | --- | --- |
| GBIF occurrence records | Individual datasets are CC0, CC BY or CC BY-NC and carry dataset-specific citations; images can be more restricted. | Country/month histograms would need dataset-by-dataset licence aggregation, DOI citation tracking and filtering of observation bias. That is a separate analysis pipeline, not a safe blanket source. |
| EOL TraitBank | EOL aggregates partner data with different partner-level licences and attribution requirements; bulk archives are very large. | Redundant with LepTraits/HOSTS/AVONET for the highest-value facts, and per-record provenance would require substantial cleaning. |
| GloBI interactions | GloBI states open reuse, but each interaction still needs its original dataset citation and many rows are noisy OCR/EOL/Wikipedia duplicates. | `eats` mixes larval hostplants with adult food; `hasHost` is closer but noisy. Useful as a gap filler only after dedupe and validation, not as the primary hostplant source. |
| Wikidata | Structured data are CC0. | Coverage and references for these regional species are sparse/inconsistent; did not justify another low-confidence merge path. |
| Wikipedia/Wikimedia text | Article prose is generally CC BY-SA; images are individually licensed. | Copying or close paraphrase would impose attribution/share-alike obligations and is not the desired original guide voice. No prose was copied. |
| Biodiversity Heritage Library scans/OCR | Metadata may be open; page scans and OCR have jurisdiction/work-specific rights, and old books often mix public-domain and later material. | Plate extraction requires bibliographic rights review and manual taxonomic mapping, not just downloading scans. |
| IUCN Red List | Terms restrict redistribution/derivative reuse; API data are not a general open-content licence. | Not reusable as a bulk content source. Use public links/citations where needed instead. |
| BirdLife Data Zone, HBW/Birds of the World, eBird/Avibase species accounts | Copyrighted species accounts/media; broad redistribution and derivative rights were not established. | Not reusable for pack prose or traits without permission/licence. They remain expert references, not ingestible content sources. |
| xeno-canto | Individual recordings have their own Creative Commons terms. | Existing audio integration is separate from field-content remediation; no new use was needed. |

## Fact coverage after `species-content-2026-11-27`

Counts are exact rows in the working tree. “Key features” here means sourced measurements/wingspan, **not visual diagnostic markings**.

| Pack | Rows | Key features | Habitat | Filter trait values | Month rows | Hostplant rows | Remaining major blockers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `bird-th` | 1,493 | 1,221 (81.8%) | 1,221 (81.8%) | 0 | 0 | n/a | No visual field-mark source; no verified seasonal month source; 272 exact-name AVONET misses; image coverage incomplete; remaining plates are explicit placeholders. |
| `butterfly-th` | 1,119 | 926 (82.8%) | 609 (54.4%) | 923 (82.5%) | 59 (5.3%) | 655 (58.5%) | Visual pattern/colour traits absent; regional phenology extraction sparse; synonyms/taxonomic mismatches; image coverage incomplete; remaining plates are explicit placeholders. |
| `butterfly-vn` | 1,429 | 770 (53.9%) | 753 (52.7%) | 769 (53.8%) | 69 (4.8%) | 764 (53.5%) | Same butterfly blockers; Vietnam direct literature extraction especially sparse; image coverage is incomplete; remaining plates are explicit placeholders. |

Across the 1,919 unique butterfly species in the two packs, exact-name LepTraits data cover 1,467 (76.4%) and non-lab HOSTS rows cover 700 (36.5%); only 93 have extractable exact-name regional month rows. These numbers are coverage, not editorial completeness.

## Plate remediation blockers, quantified

| Pack | Archetype images | Other displayed images | Rows flagged placeholder | Dominant rights problem |
| --- | ---: | ---: | ---: | --- |
| `bird-th` | 1,390 | 103 | 1,408 | 558 unrecorded references; 450 CC BY-NC; 248 all-rights-reserved; 97 ND/NC-ND rows. |
| `butterfly-th` | 941 | 178 | 946 | 578 CC BY-NC; 151 all-rights-reserved; 105 unrecorded; 53 ND/NC-ND rows. |
| `butterfly-vn` | 1,429 | 0 | 1,429 | Reference rights were never recorded; local JPG files do not establish reuse rights. |

A viable plate programme requires (1) a source image whose actual licence permits derivative illustration and the intended distribution, (2) author/source/licence captured per file, (3) species-level identification review, (4) plate generation/manual correction, and (5) media upload/deployment. Wikimedia Commons or suitably licensed iNaturalist photos are candidate inputs, but coverage must be measured after those filters. Mass generation from NC/ND/all-rights-reserved/unrecorded references is not defensible.

## What expert or permission input is still required

- A regional taxonomist/editor must review synonym mapping before exact-name misses are filled through alternate taxonomies.
- A Thailand bird field-guide author/editor or a truly open species-account dataset is needed for visual diagnostic marks, vocalisation text and local seasonal occurrence. AVONET does not supply those.
- A regional lepidopterist/editor must review visual wing-pattern traits, validate hostplants for local relevance, and interpret sparse/incomplete LepTraits record extraction for Vietnam and Thailand seasonality.
- A rights holder or explicitly licensed replacement image is required for each restricted/untraceable plate. Expert review is still needed even when the licence is valid.
- `bird-vn` legacy generated/redrawn plates without recorded source pages are now withheld rather than displayed; remaining image coverage gaps still need expert taxonomic review and rights-cleared source photos.

## Species-image acquisition (2026-11-27)

Wikimedia Commons, iNaturalist and GBIF occurrence media are adopted only under strict identity and image-level-rights pipelines. Commons requires exact Wikidata P225/P18 evidence or direct membership in an exact scientific-name Commons category, machine-readable author, source page, licence variant/URL, and CC0/public domain/CC BY/CC BY-SA. Multi-taxon plates, conflicting Latin titles, sonograms, maps, unclear attribution and shared cross-name images are rejected. iNaturalist requires research-grade observations and per-photo open licences. GBIF occurrence media are filtered to exact species keys/ranks and must carry the open licence and creator/rights-holder on the media object itself; dataset licences are never substituted. Catalogue/register pages, specimen labels/drawers and specimen-fragment-only media are rejected as non-organism evidence even when openly licensed.

A limited synonym route is present only for same-rank orthographic variants or same-epithet genus combinations recorded as exact synonym usages in GBIF source checklists. Those rows carry `taxonomyReview` with original/query names, source dataset keys/titles, usage keys and `manualReviewRequired: true`; rank-changing, different-epithet, ambiguous and colliding synonym mappings are withheld.

Final staged candidate coverage in this working branch: `bird-vn` 955/962 (99.3%), `butterfly-vn` 1,135/1,429 (79.4%), `bird-th` 1,456/1,493 (97.5%), `butterfly-th` 1,062/1,119 (94.9%); total **4,608/5,003 rows (92.1%)**, split into **4,588 strict exact-name verified rows** and **20 provisional synonym-review rows**. Source-model rows are 3,982 Wikidata/P18 Commons, 48 exact Commons category, 418 iNaturalist, and 160 GBIF occurrence-media rows (20 total rows across sources carry synonym manual-review flags; model counts overlap packs because the same species can recur). Every remaining row is an explicit archetype placeholder rather than an unverified legacy plate.

**Staged is not yet delivered.** The 4,608 derivatives exist locally and are hash-documented in `data/media/pack-media-release.json` (194,907,288 bytes), but a fresh git checkout contains no raster derivatives and production probes of representative new `/packs/...` object URLs currently return 404. Live user-facing coverage from this branch is therefore 0 until the approved R2 upload and media-route probe in `docs/guide-image-media-rollout.md` complete. This is a release blocker, not a silent data gap.

Exact machine-readable coverage and per-pack placeholder reasons are in `data/media/image-coverage-report-2026-11-27.json`; unresolved names/reasons are in `data/media/unresolved-species-images-2026-11-27.json` (395 rows / 362 unique names), with the owner action packet in `data/media/remaining-species-assets-owner-packet-2026-11-27.md`. Acquisition evidence is in the Commons, Commons-category, iNaturalist, synonym-iNaturalist, GBIF taxonomy and GBIF occurrence-media manifests under `data/media/`.
