#!/usr/bin/env python3
import unittest
from unittest.mock import patch

import acquire_inat_species_images as inat


def obs(name, rank="species", lic="cc-by"):
    return {
        "id": 123, "uri": "https://www.inaturalist.org/observations/123",
        "taxon": {"id": 44, "name": name, "rank": rank},
        "user": {"login": "observer"},
        "photos": [{"id": 99, "license_code": lic, "url": "https://photos/square.jpg", "attribution": "(c) A Photographer, some rights reserved (CC BY)", "original_dimensions": {"width": 1000, "height": 800}}],
    }


class INatSpeciesImageTests(unittest.TestCase):
    def test_creator_parse(self):
        self.assertEqual(inat.creator_from_attribution("(c) A Photographer, some rights reserved (CC BY)", {}), "A Photographer")

    def test_exact_taxon_name_required(self):
        data = {"results": [obs("Other species")]}
        with patch.object(inat.common, "http_json", return_value=data):
            self.assertEqual(inat.query_species("Alpha species")["status"], "no-exact-open-photo")

    def test_research_species_photo_accepted_with_rights_evidence(self):
        data = {"results": [obs("Alpha species")]}
        with patch.object(inat.common, "http_json", return_value=data):
            rec = inat.query_species("Alpha species")
        self.assertEqual(rec["status"], "accepted")
        self.assertEqual(rec["licenseFamily"], "cc-by")
        self.assertEqual(rec["licenseUrl"], "https://creativecommons.org/licenses/by/4.0/")
        self.assertEqual(rec["creator"], "A Photographer")

    def test_nc_photo_rejected(self):
        data = {"results": [obs("Alpha species", lic="cc-by-nc")]}
        with patch.object(inat.common, "http_json", return_value=data):
            self.assertEqual(inat.query_species("Alpha species")["status"], "no-exact-open-photo")


if __name__ == "__main__":
    unittest.main()
