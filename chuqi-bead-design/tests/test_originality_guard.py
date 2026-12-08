"""初柒 CHU QI | account 117148516 | V4.3: synthetic local repetition tests."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps, PngImagePlugin

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("originality_guard", ROOT / "modules" / "originality_guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def candidate(cid="A", **changes):
    result = {"id": cid, "structure": dict(zip(guard.DIMENSIONS,
              ("elongated", "stretch", "side", "horizontal", "under_back", "large_flat_blocks")))}
    result["structure"].update(changes)
    return result


class RepetitionChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def make_art(self, name, color=(220, 60, 50, 255), opaque=False):
        image = Image.new("RGBA", (80, 80), (255, 255, 255, 255) if opaque else (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.polygon([(8, 57), (15, 22), (32, 29), (38, 9), (52, 39), (69, 50), (60, 65), (23, 61)], fill=color)
        draw.rectangle((18, 33, 23, 38), fill=(5, 5, 5, 255))
        path = self.root / name
        image.save(path)
        return path

    def test_palette_and_accessory_changes_do_not_make_new_structure(self):
        a, b = candidate(), candidate("B")
        a["palette_intent"], b["palette_intent"] = "red", "blue"
        b["accessory"] = "hat"
        report = guard.evaluate({"candidates": [a, b]})
        self.assertEqual(report["decision"], "revise_or_review")
        self.assertEqual(report["structure_comparisons"][0]["changed_label_dimensions"], [])

    def test_different_labels_do_not_certify_originality(self):
        b = candidate("B", silhouette="ring", action="sleep", viewpoint="top", composition="offset_ring")
        report = guard.evaluate({"candidates": [candidate(), b]})
        self.assertEqual(report["decision"], "no_local_flags_manual_review_still_required")
        self.assertEqual(report["web_reverse_search"], "not_run")
        self.assertEqual(report["copyright_assessment"], "not_performed")

    def test_label_normalization_does_not_hide_reuse(self):
        b = candidate("B", silhouette="  ELONGATED  ")
        report = guard.evaluate({"candidates": [candidate(), b]})
        self.assertEqual(len(report["structure_comparisons"][0]["changed_label_dimensions"]), 0)

    def test_supplied_history_reuse_is_detected(self):
        history = {"records": [{"work_id": "past-1", "candidates": [candidate("old")]}]}
        report = guard.evaluate({"candidates": [candidate()]}, history)
        self.assertTrue(any(f["code"] == "structure_repeat_hint" for f in report["findings"]))
        self.assertEqual(report["history_candidates_compared"], 1)

    def test_demo_history_is_not_user_history(self):
        history = {"records": [{"is_demo": True, "candidates": [candidate("old")]}]}
        self.assertEqual(guard.evaluate({"candidates": [candidate()]}, history)["history_candidates_compared"], 0)

    def test_missing_history_and_image_are_explicit(self):
        report = guard.evaluate({"stage": "image", "candidates": [candidate()]})
        self.assertEqual(report["history_status"], "not_provided")
        self.assertTrue(any(f["code"] == "image_not_supplied" for f in report["findings"]))

    def test_missing_structure_not_counted_as_different(self):
        a = candidate()
        a["structure"]["action"] = None
        report = guard.evaluate({"candidates": [a, candidate("B")]})
        self.assertEqual(report["structure_comparisons"][0]["status"], "insufficient_data")

    def test_incomplete_history_does_not_hide_missing_evidence(self):
        past = candidate("past")
        past["structure"]["viewpoint"] = None
        report = guard.evaluate({"candidates": [candidate()]}, {"records": [{"candidates": [past]}]})
        self.assertTrue(any(f["code"] == "insufficient_history_structure" for f in report["findings"]))

    def test_same_file_and_reencoded_png_are_distinguished(self):
        first = self.make_art("one.png")
        feature = guard.image_features(first)
        self.assertEqual(guard.compare_images(feature, feature)["kind"], "identical_file")
        meta = PngImagePlugin.PngInfo()
        meta.add_text("test", "reencoded")
        with Image.open(first) as image:
            image.save(self.root / "two.png", pnginfo=meta, compress_level=1)
        second = guard.image_features(self.root / "two.png")
        self.assertNotEqual(feature["file_sha256"], second["file_sha256"])
        self.assertEqual(guard.compare_images(feature, second)["kind"], "identical_pixels")

    def test_horizontal_mirror_produces_review_hint(self):
        first = self.make_art("one.png")
        with Image.open(first) as image:
            ImageOps.mirror(image).save(self.root / "mirror.png")
        result = guard.compare_images(guard.image_features(first), guard.image_features(self.root / "mirror.png"))
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["minimum_dhash_distance_64bits"], 0)

    def test_recolor_retains_alpha_shape_hint(self):
        first = self.make_art("one.png")
        second = self.make_art("blue.png", (30, 90, 230, 255))
        result = guard.compare_images(guard.image_features(first), guard.image_features(second))
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["maximum_alpha_mask_iou"], 1.0)

    def test_opaque_white_is_not_assumed_transparent(self):
        first = self.make_art("white.png", opaque=True)
        self.assertIsNone(guard.image_features(first)["masks"])

    def test_unreadable_and_empty_images_are_recorded(self):
        a = candidate()
        a["image_path"] = "missing.png"
        report = guard.evaluate({"stage": "image", "candidates": [a]}, base=self.root)
        self.assertTrue(any(f["code"] == "image_unreadable" for f in report["findings"]))
        Image.new("RGBA", (12, 12)).save(self.root / "empty.png")
        with self.assertRaises(ValueError):
            guard.image_features(self.root / "empty.png")

    def test_duplicate_ids_and_invalid_history_fail_loudly(self):
        with self.assertRaises(ValueError):
            guard.evaluate({"candidates": [candidate(), candidate()]})
        with self.assertRaises(ValueError):
            guard.evaluate({"candidates": [candidate()]}, {"records": "invalid"})

    def test_cli_uses_record_relative_paths_and_writes_report(self):
        self.make_art("one.png")
        a = candidate()
        a["image_path"] = "one.png"
        record = self.root / "record.json"
        record.write_text(json.dumps({"stage": "image", "candidates": [a]}), encoding="utf-8")
        output = self.root / "review.json"
        result = subprocess.run([sys.executable, str(ROOT / "modules/originality_guard.py"), str(record), "--output", str(output)], capture_output=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["local_images_read"], 1)
        self.assertEqual(report["decision"], "no_local_flags_manual_review_still_required")


if __name__ == "__main__":
    unittest.main()
