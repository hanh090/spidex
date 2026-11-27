#!/usr/bin/env python3
"""Self-checks for exact-category Commons species-image acquisition."""
import unittest

from acquire_commons_category_images import build_records, candidate_from_file, normalized_words, title_has_name
from acquire_commons_species_images import canonical_file_title


def file_info(license_code="cc-by-4.0", artist="A Photographer", width=1200, height=900, categories=None):
    return {
        "pageid": 123,
        "categories": categories or ["Category:Alpha example"],
        "imageinfo": {
            "width": width, "height": height, "mime": "image/jpeg",
            "url": "https://upload.example/original.jpg", "thumburl": "https://upload.example/640.jpg",
            "descriptionurl": "https://commons.example/wiki/File:Alpha_example.jpg", "user": "uploader",
            "extmetadata": {
                "License": license_code,
                "LicenseShortName": license_code.upper(),
                "LicenseUrl": "https://creativecommons.org/licenses/by/4.0/",
                "Artist": artist,
            },
        },
    }


class CommonsCategoryImageTests(unittest.TestCase):
    def test_exact_category_candidate_requires_open_license_and_author(self):
        category = {"categoryTitle": "Category:Alpha example", "pageid": 9}
        rec, status = candidate_from_file("Alpha example", "File:Alpha example photo.jpg", file_info(), category)
        self.assertEqual(status, "accepted")
        self.assertEqual(rec["sourceSystem"], "commons-category")
        self.assertEqual(rec["licenseFamily"], "cc-by")
        self.assertEqual(rec["creator"], "A Photographer")
        self.assertTrue(rec["exactTitleMatch"])

    def test_nc_nd_missing_author_tiny_and_maps_are_rejected(self):
        category = {"categoryTitle": "Category:Alpha example", "pageid": 9}
        for kwargs in (
            {"license_code": "cc-by-nc-4.0"},
            {"license_code": "cc-by-nd-4.0"},
            {"artist": ""},
            {"width": 200},
        ):
            rec, _status = candidate_from_file("Alpha example", "File:Alpha example photo.jpg", file_info(**kwargs), category)
            self.assertIsNone(rec)
        rec, status = candidate_from_file("Alpha example", "File:Alpha example distribution map.jpg", file_info(), category)
        self.assertIsNone(rec)
        self.assertEqual(status, "map-rejected")

    def test_multi_species_plate_and_unknown_by_author_are_rejected(self):
        category = {"categoryTitle": "Category:Alpha example", "pageid": 9}
        multi = file_info(categories=["Category:Alpha example", "Category:Beta other"])
        rec, status = candidate_from_file("Alpha example", "File:Alpha example photo.jpg", multi, category)
        self.assertIsNone(rec)
        self.assertEqual(status, "multi-taxon-categories")
        unknown = file_info(artist="Unknown author Unknown author")
        rec, status = candidate_from_file("Alpha example", "File:Alpha example photo.jpg", unknown, category)
        self.assertIsNone(rec)
        self.assertEqual(status, "attribution-rejected")

    def test_shared_selected_file_across_names_is_withheld(self):
        names = ["Alpha one", "Beta two"]
        categories = {name: {"categoryTitle": "Category:" + name, "pageid": i + 1, "exists": True} for i, name in enumerate(names)}
        members = {name: {"files": ["File:Shared.jpg"], "fileCount": 1} for name in names}
        files = {canonical_file_title("File:Shared.jpg"): file_info(categories=[])}
        records = build_records(names, categories, members, files)
        self.assertEqual(records["Alpha one"]["status"], "ambiguous-shared-image")
        self.assertEqual(records["Beta two"]["status"], "ambiguous-shared-image")

    def test_normalized_exact_title_match(self):
        self.assertEqual(normalized_words("File:Alpha_example (1).JPG"), "file alpha example 1 jpg")
        self.assertTrue(title_has_name("File:Alpha_example (1).JPG", "Alpha example"))
        self.assertFalse(title_has_name("File:Beta example.JPG", "Alpha example"))


if __name__ == "__main__":
    unittest.main()
