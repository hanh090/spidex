# Realistic sequence and batching plan — do not send before owner approval

## Gate 0 — owner approval

Approve or edit recipients, exact row lists, and message text first. Nothing in this package has been sent. The owner packet remains the source of truth: `data/media/remaining-species-assets-owner-packet-2026-11-27.md`.

## Batch A1 — taxonomy review before most image outreach

Recipients: C02 Alexander L. Monastyrskii and/or C03 Vu Van Lien / VNMN for butterflies; C07 BCST for Thai birds; C08 BirdLife/Vietnam routing for Vietnam birds. C04 is only a routing fallback.

Ask for keep/rename/merge/drop/uncertain decisions on:

- all 76 taxonomic-ambiguity rows;
- all 20 provisional synonym-mediated image rows;
- the 39 obvious Palearctic outlier butterfly rows (31 Polyommatus, 5 Hyponephele, 2 Pyrgus, 1 Pseudochazara);
- all 7 bird hybrid rows;
- all unresolved names already matched only to subspecies accounts.

Expected effect: this may reduce the real image gap substantially because many apparent Vietnam butterfly gaps look like checklist/content errors rather than missing photographs. Do not ask photographers for those rows until this returns.

Suggested follow-up: 10–14 days, then one polite reminder.

## Batch B1 — highest-coverage butterfly archive permission

Recipient: C01 Yutaka Inayoshi, after taxonomy filtering.

Potential maximum before taxonomy filtering: 122 rows / 104 unique names with exact account pages and visible photo images; 193 rows / 167 unique names have exact or trinomial accounts when pages without parsed photos are included. The photo-covered rows split 96 `butterfly-vn` and 26 `butterfly-th`.

Complication: the site is all-rights-reserved and photo credits are mixed. In the matched scan, parsed credits include K.Saito, H.Onodera, A.Giudici, S.Atdhabhan, S.Sophonviwatkul, K.Phongpiyamit, K.Yano, T.Aoyama and others. Ask Inayoshi to identify which images he can license himself and which require separate photographers.

Practical ask: start with the owner-approved top subset rather than all 104 names; prioritize valid Vietnam endemics/rare species and rows with no alternative.

## Batch B2 — bird archive licensing

Recipient: C06 Cornell Lab / Macaulay Library media-request process.

Potential maximum before taxonomy filtering: 37 non-hybrid unresolved bird rows / 35 unique non-hybrid names. Exact assets are not yet selected, so this is archive potential rather than verified coverage. Ask BCST/BirdLife taxonomy questions first or in parallel only if the owner wants speed; do not license images for names likely to be renamed or removed.

Commercial use is explicitly a permission-request case. Expect attribution and fee/term negotiation.

## Batch B3 — targeted direct photographer permissions

Recipients after owner approval: C12 SL Liew first because the public iNaturalist profile is current; C11 Les Day, C13 the_mahadev and C14 dilophobia as targeted backups/overlap coverage. Use the smallest recipient subset needed rather than messaging everyone about the same species.

Potential maximum from the complete exact-name iNaturalist scan: SL Liew 20 rows / 15 species; Les Day 24 rows / 16 species; the_mahadev 17 rows / 13 species; dilophobia 19 rows / 13 species. These overlap heavily: the four-person union is 47 rows / 34 species (26 butterfly-vn and 21 butterfly-th), not the arithmetic sum. Les Day + SL Liew alone cover 38 rows / 27 species. Use exact observation/photo IDs from the species map and ask for explicit permission or a licence change. Do not scrape private contact details; use public iNaturalist profile messaging only.

Do not prioritize the Turkish/Palaearctic iNaturalist observers yet. Their photos often cover Polyommatus/Hyponephele rows, but those rows are themselves biogeographically implausible for Vietnam and need taxonomy review first.

## Batch B4 — Thailand butterfly fallback

Recipient: C09 Antonio Giudici / ThaiButterflies contact form.

Potential maximum: 27 rows / 21 species exact atlas matches, mostly overlapping Inayoshi coverage. Because the site credits multiple photographers, use it as a fallback or as a way to identify the correct photographer for specific Thailand species.

## Batch B5 — museum/archive fallback only

Recipient: C10 Harvard MCZ Entomology if owner accepts specimen imagery and possible fee/one-time terms.

Potential maximum from the scan: 18 rows / 17 species, but the indexed rights are CC BY-NC-SA and many rows overlap taxonomically uncertain or biogeographically suspect taxa. Do not treat this as a preferred visual source for a field guide.

## Source lane S01 — Naturalis open media, no outreach required

The Naturalis API exposes image-level CC0 1.0 metadata and exact-name hits for 16 unresolved names. I visually spot-checked the leading candidate per species. Most butterfly candidates were specimen labels, empty unit trays, or poor/fragmentary preparations rather than usable organism photographs; the bird candidates were whole study skins but not normal field-comparison views. I therefore added no images in this pass. Revisit only if an owner explicitly decides curated study-skin images are acceptable for particular birds, and then record that editorial decision.

A parallel iNaturalist scan found no new directly acquirable exact-binomial open photos. Its few CC-BY hits were either a different hybrid combination (`Anas platyrhynchos × poecilorhyncha × Mareca sibilatrix`, not the pack row) or subspecies-level observations (`Capila hainana hainana`, `Hasora proxissima siamica`). Those fail the existing strict exact-taxon pipeline and need expert/owner confirmation before any use.

## Operational cadence

1. Owner approves/edits the contact matrix, row subsets, and text.
2. Send taxonomy requests first; log them in the response tracker.
3. While waiting, prepare recipient-specific row extracts but do not send them.
4. After taxonomy answers, send B1 Inayoshi and B2 Cornell with corrected species lists.
5. Send B3/B4 only for rows still unresolved after archive responses.
6. Use B5 only after a specific editorial decision to accept museum specimens.
7. For every affirmative response, capture the exact fields in `species-image-licence-fields-2026-12-01.csv`, save response evidence, then run the existing acquisition/validation pipeline locally. No R2 upload or deployment without separate approval.
