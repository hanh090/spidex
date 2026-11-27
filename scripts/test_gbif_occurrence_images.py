#!/usr/bin/env python3
import unittest

from acquire_gbif_occurrence_images import candidate_from_occurrence, media_license, occurrence_matches


def occurrence(media):
    return {
        "key": 1, "speciesKey": 10, "taxonKey": 10, "species": "Alpha example", "taxonRank": "SPECIES",
        "datasetKey": "ds", "media": media,
    }


def media(license="https://creativecommons.org/licenses/by/4.0/", creator="A Photographer"):
    return {
        "type": "StillImage", "format": "image/jpeg", "identifier": "https://example.org/image.jpg",
        "license": license, "creator": creator, "references": "https://example.org/photo",
    }


class GbifOccurrenceImageTests(unittest.TestCase):
    def test_open_media_license_variants_and_closed_rejection(self):
        self.assertEqual(media_license("https://creativecommons.org/licenses/by-sa/3.0/")[0], "cc-by-sa")
        self.assertEqual(media_license("https://creativecommons.org/publicdomain/zero/1.0/")[0], "cc0")
        self.assertIsNone(media_license("https://creativecommons.org/licenses/by-nc/4.0/"))
        self.assertIsNone(media_license("all rights reserved"))

    def test_exact_species_match_rejects_higher_or_different_taxon(self):
        occ = occurrence([media()])
        self.assertTrue(occurrence_matches(occ, "Alpha example", "Alpha example", 10))
        occ["species"] = "Beta example"
        self.assertFalse(occurrence_matches(occ, "Alpha example", "Alpha example", 10))

    def test_candidate_requires_exact_taxon_open_license_and_attribution(self):
        rec, status = candidate_from_occurrence(occurrence([media()]), "Alpha example", "Alpha example", 10)
        self.assertEqual(status, "accepted")
        self.assertEqual(rec["licenseFamily"], "cc-by")
        rec, status = candidate_from_occurrence(occurrence([media(creator="")]), "Alpha example", "Alpha example", 10)
        self.assertIsNone(rec)
        self.assertEqual(status, "attribution-rejected")
        rec, status = candidate_from_occurrence(occurrence([media(license="https://creativecommons.org/licenses/by-nc/4.0/")]), "Alpha example", "Alpha example", 10)
        self.assertIsNone(rec)
        self.assertEqual(status, "no-open-media-license")


if __name__ == "__main__":
    unittest.main()
