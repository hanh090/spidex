#!/usr/bin/env python3
import unittest

from acquire_gbif_occurrence_images import NON_ORGANISM_MEDIA_IDENTIFIERS, candidate_from_occurrence, gbif_image_cache_url, media_license, occurrence_matches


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

    def test_gbif_cache_url_is_md5_of_publisher_media_identifier(self):
        rec = {"gbifOccurrenceKey": 2005380410, "mediaUrl": "https://inaturalist-open-data.s3.amazonaws.com/photos/31610070/original.jpg"}
        self.assertEqual(
            gbif_image_cache_url(rec),
            "https://api.gbif.org/v1/image/cache/occurrence/2005380410/media/568639b65b65ddb9090d3d6ef1abce14",
        )

    def test_catalogue_register_and_tag_media_are_not_species_portraits(self):
        for title in ("Catalog vol.107_535476-535500", "Bird Group Collector's Register: Aves", "USNM 123 Example TAG1"):
            item = media()
            item["title"] = title
            rec, status = candidate_from_occurrence(occurrence([item]), "Alpha example", "Alpha example", 10)
            self.assertIsNone(rec)
            self.assertEqual(status, "non-organism-title-rejected")
        item = media()
        item["title"] = "USNM 123 Alpha example VEN"
        rec, status = candidate_from_occurrence(occurrence([item]), "Alpha example", "Alpha example", 10)
        self.assertEqual(status, "accepted")

    def test_manually_reviewed_non_organism_media_is_rejected(self):
        item = media()
        item["identifier"] = sorted(NON_ORGANISM_MEDIA_IDENTIFIERS)[0]
        rec, status = candidate_from_occurrence(occurrence([item]), "Alpha example", "Alpha example", 10)
        self.assertIsNone(rec)
        self.assertEqual(status, "non-organism-rejected")

    def test_naturalis_label_scan_identifier_is_rejected(self):
        item = media()
        item["identifier"] = "https://medialib.naturalis.nl/file/id/RMNH.INS.351800_0001/format/large"
        rec, status = candidate_from_occurrence(occurrence([item]), "Alpha example", "Alpha example", 10)
        self.assertIsNone(rec)
        self.assertEqual(status, "non-organism-rejected")


if __name__ == "__main__":
    unittest.main()
