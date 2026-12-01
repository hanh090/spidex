#!/usr/bin/env python3
import unittest

from acquire_synonym_inat_species_images import eligible_synonyms, same_rank_target, taxonomy_review


class SynonymInatTests(unittest.TestCase):
    def test_same_rank_species_target_only(self):
        row = {"acceptedUsage": {"rank": "SPECIES"}}
        self.assertTrue(same_rank_target("Alpha example", "Beta example", row))
        self.assertFalse(same_rank_target("Alpha example", "Beta example subsp", row))
        self.assertFalse(same_rank_target("Alpha example x beta", "Beta example", row))

    def test_eligibility_rejects_rank_change_and_collision(self):
        taxonomy = {
            "Alpha example": {"status": "exact-synonym", "queryName": "Beta example", "queryUsageKey": 1, "queryAcceptedUsageKey": 2, "acceptedUsage": {"rank": "SPECIES"}},
            "Gamma example": {"status": "exact-synonym", "queryName": "Beta example", "queryUsageKey": 3, "queryAcceptedUsageKey": 2, "acceptedUsage": {"rank": "SPECIES"}},
            "Delta example": {"status": "exact-synonym", "queryName": "Epsilon example subsp", "queryUsageKey": 4, "queryAcceptedUsageKey": 5, "acceptedUsage": {"rank": "SUBSPECIES"}},
            "Zeta example": {"status": "exact-synonym", "queryName": "Zeta other", "queryUsageKey": 6, "queryAcceptedUsageKey": 7, "acceptedUsage": {"rank": "SPECIES"}},
        }
        eligible, rejected = eligible_synonyms(list(taxonomy), taxonomy, {})
        self.assertEqual(eligible, {})
        self.assertEqual(rejected["Alpha example"]["status"], "accepted-taxon-collision-rejected")
        self.assertEqual(rejected["Delta example"]["status"], "rank-changing-synonym-rejected")
        self.assertEqual(rejected["Zeta example"]["status"], "uncertain-different-epithet-synonym-rejected")

    def test_taxonomy_review_records_manual_flag_and_source_keys(self):
        row = {
            "queryUsageKey": 10, "queryAcceptedUsageKey": 20, "reviewReason": "exact synonym",
            "independentDatasetCount": 2, "synonymEvidenceCount": 3,
            "backboneUsage": {"key": 10, "accepted": "Beta example Author"},
            "acceptedUsage": {"scientificName": "Beta example Author"},
            "exactSynonymUsages": [{"datasetKey": "ds", "constituentKey": "src"}],
        }
        review = taxonomy_review("Alpha example", "Beta example", row, {"ds": {"title": "Checklist"}, "src": {"title": "Source"}})
        self.assertTrue(review["manualReviewRequired"])
        self.assertEqual(review["originalName"], "Alpha example")
        self.assertEqual(review["queryName"], "Beta example")
        self.assertEqual(review["acceptedUsageKey"], 20)
        self.assertEqual(review["datasetEvidence"][0]["title"], "Checklist")


if __name__ == "__main__":
    unittest.main()
