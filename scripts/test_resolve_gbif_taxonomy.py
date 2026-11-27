#!/usr/bin/env python3
import unittest

from resolve_gbif_taxonomy import BACKBONE_DATASET, classify_exact_usages, exact_usages, expected_rank


class GbifTaxonomyResolutionTests(unittest.TestCase):
    def test_exact_backbone_accepted_species_needs_no_synonym_review(self):
        rows = [{
            "key": 1, "datasetKey": BACKBONE_DATASET, "scientificName": "Alpha example Author",
            "canonicalName": "Alpha example", "rank": "SPECIES", "taxonomicStatus": "ACCEPTED",
            "nameType": "SCIENTIFIC",
        }]
        row = classify_exact_usages("Alpha example", rows)
        self.assertEqual(row["status"], "exact-accepted")
        self.assertEqual(row["queryName"], "Alpha example")
        self.assertFalse(row["manualReviewRequired"])

    def test_exact_backbone_synonym_is_flagged_for_review(self):
        rows = [{
            "key": 2, "datasetKey": BACKBONE_DATASET, "scientificName": "Alpha example Author",
            "canonicalName": "Alpha example", "rank": "SPECIES", "taxonomicStatus": "SYNONYM",
            "acceptedKey": 3, "accepted": "Beta example Author", "species": "Beta example",
            "nameType": "SCIENTIFIC",
        }]
        row = classify_exact_usages("Alpha example", rows)
        self.assertEqual(row["status"], "exact-synonym")
        self.assertEqual(row["queryName"], "Beta example")
        self.assertEqual(row["queryAcceptedUsageKey"], 3)
        self.assertTrue(row["manualReviewRequired"])

    def test_conflicting_exact_synonyms_are_ambiguous(self):
        rows = [
            {"key": 2, "datasetKey": "a", "canonicalName": "Alpha example", "rank": "SPECIES", "taxonomicStatus": "SYNONYM", "acceptedKey": 3, "accepted": "Beta example", "species": "Beta example", "nameType": "SCIENTIFIC"},
            {"key": 4, "datasetKey": "b", "canonicalName": "Alpha example", "rank": "SPECIES", "taxonomicStatus": "SYNONYM", "acceptedKey": 5, "accepted": "Gamma example", "species": "Gamma example", "nameType": "SCIENTIFIC"},
        ]
        row = classify_exact_usages("Alpha example", rows)
        self.assertEqual(row["status"], "ambiguous-taxonomy")
        self.assertEqual(len(row["conflictingTargets"]), 2)

    def test_exact_usage_filter_and_rank_expectations(self):
        rows = [
            {"canonicalName": "Alpha example", "nameType": "SCIENTIFIC"},
            {"canonicalName": "Alpha examplea", "nameType": "SCIENTIFIC"},
        ]
        self.assertEqual(len(exact_usages("Alpha example", rows)), 1)
        self.assertEqual(expected_rank("Alpha example"), "SPECIES")
        self.assertEqual(expected_rank("Alpha example subspecies"), "INFRASPECIFIC")
        self.assertEqual(expected_rank("Alpha example × beta"), "HYBRID")


if __name__ == "__main__":
    unittest.main()
