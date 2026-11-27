#!/usr/bin/env python3
"""Self-checks for the pack media release manifest and availability gate."""
import json
import unittest

from check_pack_media import object_key, refs_from_text, validate_objects


def valid_object(**overrides):
    obj = {
        "pack": "bird-vn",
        "path": "img/wmc-example-123e49bb973e.webp",
        "key": "bundled/bird-vn/img/wmc-example-123e49bb973e.webp",
        "sha256": "123e49bb973e" + "0" * 52,
        "bytes": 1000,
        "contentType": "image/webp",
    }
    obj.update(overrides)
    return obj


class PackMediaTests(unittest.TestCase):
    def test_refs_include_species_and_trait_images(self):
        manifest = json.dumps({"traitSchema": {"traits": [{"options": [{"img": "img/ref-size.svg"}]}]}})
        species = json.dumps({
            "sciName": "Example species",
            "images": [{"thumbUrl": "img/example.webp", "fullUrl": "img/example.webp"}],
        })
        refs, rows, specific, invalid = refs_from_text(manifest, species)
        self.assertEqual(refs, {"img/ref-size.svg", "img/example.webp"})
        self.assertEqual((rows, specific), (1, 1))
        self.assertEqual(invalid, set())

    def test_unsafe_or_external_refs_are_invalid_not_silent(self):
        manifest = json.dumps({"traitSchema": {"traits": []}})
        species = json.dumps({
            "sciName": "Example species",
            "images": [{"thumbUrl": "../secret.webp"}, {"thumbUrl": "https://example.test/x.webp"}],
        })
        refs, _rows, _specific, invalid = refs_from_text(manifest, species)
        self.assertEqual(refs, set())
        self.assertEqual(invalid, {"../secret.webp", "https://example.test/x.webp"})

    def test_validate_objects_accepts_correct_r2_key(self):
        obj = valid_object()
        by_ref, errors = validate_objects([obj])
        self.assertEqual(errors, [])
        self.assertEqual(by_ref[("bird-vn", "img/wmc-example-123e49bb973e.webp")], obj)
        self.assertEqual(object_key("bird-vn", obj["path"]), obj["key"])

    def test_validate_objects_rejects_wrong_key_type_hash_and_duplicate(self):
        good = valid_object()
        bad_key = valid_object(path="img/other.webp", key="bundled/bird-vn/img/wmc-example-123e49bb973e.webp")
        bad_type = valid_object(path="img/type.webp", key="bundled/bird-vn/img/type.webp", contentType="image/png")
        bad_hash = valid_object(path="img/hash.webp", key="bundled/bird-vn/img/hash.webp", sha256="not-a-sha")
        _by_ref, errors = validate_objects([good, good, bad_key, bad_type, bad_hash])
        text = "\n".join(errors)
        self.assertIn("duplicate object", text)
        self.assertIn("key must be bundled/bird-vn/img/other.webp", text)
        self.assertIn("contentType does not match", text)
        self.assertIn("sha256 must be", text)


if __name__ == "__main__":
    unittest.main()
