#!/usr/bin/env python3
"""Self-checks for the Commons acquisition pipeline's rights/identity decisions."""
import unittest

from acquire_commons_species_images import (
    SPECIES_RANK,
    build_records,
    canonical_file_title,
    licence_family,
    select_wikidata,
    trusted_acquisition_record,
    trusted_existing_image,
)


class CommonsSpeciesImageTests(unittest.TestCase):
    def test_license_allowlist_excludes_nc_nd_gpl_and_unknown(self):
        self.assertEqual(licence_family("cc-by-sa-4.0"), "cc-by-sa")
        self.assertEqual(licence_family("cc-by-2.0"), "cc-by")
        self.assertEqual(licence_family("cc0"), "cc0")
        self.assertEqual(licence_family("pd"), "pd")
        self.assertIsNone(licence_family("cc-by-nc-4.0"))
        self.assertIsNone(licence_family("cc-by-nd-4.0"))
        self.assertIsNone(licence_family("gpl"))
        self.assertIsNone(licence_family("copyrighted free use"))

    def test_exact_wikidata_rows_prefer_species_rank(self):
        rows = [
            {"taxonName": "Aves example", "item": " genus", "image": "x", "rank": "genus-rank"},
            {"taxonName": "Aves example", "item": " species", "image": "http://commons.wikimedia.org/wiki/Special:FilePath/Example%20bird.jpg", "rank": SPECIES_RANK},
        ]
        selected = select_wikidata(rows, ["Aves example"])
        self.assertEqual(selected["Aves example"]["status"], "wikidata-image")
        self.assertEqual(selected["Aves example"]["fileTitle"], "File:Example bird.jpg")

    def test_shared_image_across_scientific_names_is_withheld(self):
        names = ["Alpha one", "Beta two"]
        selected = {
            name: {"sciName": name, "status": "wikidata-image", "wikidataItem": "item", "fileTitle": "File:Shared.jpg"}
            for name in names
        }
        info = {"File:Shared.jpg": {"pageid": 1, "imageinfo": {
            "width": 800, "height": 600, "mime": "image/jpeg", "url": "https://upload/original.jpg",
            "thumburl": "https://upload/thumb.jpg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:Shared.jpg",
            "user": "photographer", "extmetadata": {"License": "cc-by-sa-4.0", "LicenseShortName": "CC BY-SA 4.0", "LicenseUrl": "https://creativecommons.org/licenses/by-sa/4.0/", "Artist": "Photographer"},
        }}}
        records = build_records(names, selected, info)
        self.assertEqual(records["Alpha one"]["status"], "ambiguous-shared-image")
        self.assertEqual(records["Beta two"]["status"], "ambiguous-shared-image")

    def test_commons_title_normalization(self):
        self.assertEqual(canonical_file_title("File:example_bird.jpg"), "File:Example bird.jpg")

    def test_gbif_synonym_review_rows_keep_synonym_counter_identity(self):
        row = {
            "images": [{"thumbUrl": "img/photo.webp"}],
            "provenance": {"plate": {
                "placeholder": False,
                "referenceLicense": "cc-by",
                "model": "gbif-occurrence-media",
                "taxonomyReview": {"manualReviewRequired": True},
            }},
        }
        self.assertEqual(trusted_existing_image(row), "gbif_synonym_image")

    def test_existing_image_is_not_trusted_when_acquisition_record_is_withdrawn(self):
        row = {
            "sciName": "Alpha example",
            "images": [{"thumbUrl": "img/photo.webp"}],
            "provenance": {"plate": {
                "placeholder": False,
                "referenceLicense": "cc0",
                "model": "gbif-occurrence-media",
                "sourceSha256": "abc",
            }},
        }
        good = {"Alpha example": {"sciName": "Alpha example", "status": "downloaded", "sha256": "abc", "sourceSystem": "gbif"}}
        bad = {"Alpha example": {"sciName": "Alpha example", "status": "no-rights-cleared-gbif-media", "sourceSystem": "gbif"}}
        self.assertEqual(trusted_acquisition_record(row, ({}, {}, {}, good, {})), "gbif_image")
        self.assertIsNone(trusted_acquisition_record(row, ({}, {}, {}, bad, {})))


if __name__ == "__main__":
    unittest.main()
