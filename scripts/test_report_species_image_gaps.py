#!/usr/bin/env python3
import unittest

from report_species_image_gaps import classify_gap


class SpeciesImageGapReportTests(unittest.TestCase):
    def evidence(self, category=None, gbif=None):
        return {"commons": {}, "category": category or {}, "inat": {}, "synonym": {}, "gbif": gbif or {}}

    def test_taxonomic_collision_wins_before_rights_grouping(self):
        ev = self.evidence(category={"Alpha example": {"rejections": {"multi-taxon-categories": 1, "license-rejected": 1}}})
        self.assertEqual(classify_gap("Alpha example", "no-wikidata-image", ev), "taxonomic-ambiguity")

    def test_gbif_closed_media_is_permission_recoverable(self):
        ev = self.evidence(gbif={"Alpha example": {"rejectionCounts": {"no-open-media-license": 4}}})
        self.assertEqual(classify_gap("Alpha example", "gbif:no-rights-cleared-gbif-media", ev), "licence-attribution")

    def test_no_exact_media_is_missing_source(self):
        ev = self.evidence(gbif={"Alpha example": {"occurrencesWithMedia": 0, "rejectionCounts": {}}})
        self.assertEqual(classify_gap("Alpha example", "gbif:no-rights-cleared-gbif-media", ev), "missing-usable-source")


if __name__ == "__main__":
    unittest.main()
