"""初柒：比例保护、人工细节修补及未审阅状态的实际程序回归。"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules"))
import image_to_bead_matrix as engine


class TestDetailPreservation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.image = self.dir / "source.png"
        Image.new("RGBA", (8, 4), (255, 255, 255, 255)).save(self.image)
        self.db = self.dir / "palette.json"
        self.db.write_text(json.dumps({"records":[
            {"色号":"W", "附件底色HEX":"#FFFFFF"},
            {"色号":"D", "附件底色HEX":"#442211"},
            {"色号":"H1", "附件底色HEX":None}]}), encoding="utf-8")

    def base(self):
        return engine.build_matrix(self.image, self.db, 4, 2)

    def payload(self, matrix, **kwargs):
        cell = {"row":1,"col":1,"expected_code":"W","code":"D","feature":"眉毛","reason":"按已确认原图重建眉眼间距"}
        cell.update(kwargs)
        return {"based_on_sha256":engine.matrix_fingerprint(matrix),"cells":[cell]}

    def test_contain_preserves_rectangular_subject(self):
        m = engine.build_matrix(self.image, self.db, 8, 8)
        self.assertEqual(sum(engine.summarize(m).values()), 32)
        self.assertTrue(all(c["code"] == "EMPTY" for row in m[:2] + m[-2:] for c in row))
        self.assertTrue(all(c["code"] == "W" for row in m[2:6] for c in row))

    def test_stretch_requires_explicit_option(self):
        m = engine.build_matrix(self.image, self.db, 8, 8, fit="stretch")
        self.assertEqual(engine.summarize(m), {"W":64})

    def test_partial_alpha_is_not_squared(self):
        Image.new("RGBA", (8, 4), (255,255,255,100)).save(self.image)
        small = engine.sample_artwork(self.image, 8, 8)
        self.assertEqual(small.getpixel((3,3))[3], 100)

    def test_repeated_rgb_uses_one_matching_call(self):
        with patch.object(engine, "nearest_colors", wraps=engine.nearest_colors) as mocked:
            m = self.base()
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(engine.summarize(m), {"W":8})

    def test_edit_keeps_input_and_recounts_exports(self):
        m = self.base()
        original = copy.deepcopy(m)
        fixed = engine.apply_cell_corrections(m, self.db, self.payload(m))
        self.assertEqual(m, original)
        self.assertEqual(engine.summarize(fixed), {"D":1,"W":7})
        self.assertEqual(fixed[0][0]["matched_hex"], "#442211")
        self.assertIsNone(fixed[0][0]["delta_e00"])
        _, jsonp, _ = engine.export(fixed, self.dir)
        data = json.loads(jsonp.read_text(encoding="utf-8"))
        self.assertEqual(data["manual_correction_cells"], 1)
        self.assertEqual(data["visual_detail_status"], "not_reviewed")

    def test_transparency_edit_updates_counts(self):
        m = self.base()
        fixed = engine.apply_cell_corrections(m, self.db, self.payload(m, code="EMPTY"))
        self.assertEqual(sum(engine.summarize(fixed).values()), 7)
        self.assertNotIn("matched_hex", fixed[0][0])

    def test_stale_matrix_is_rejected(self):
        m = self.base()
        payload = self.payload(m)
        m[0][1]["code"] = "D"
        with self.assertRaisesRegex(ValueError, "基础矩阵"):
            engine.apply_cell_corrections(m, self.db, payload)

    def test_out_of_bounds_is_rejected(self):
        m = self.base()
        with self.assertRaisesRegex(ValueError, "坐标"):
            engine.apply_cell_corrections(m, self.db, self.payload(m, row=3))

    def test_pending_h1_is_rejected(self):
        m = self.base()
        with self.assertRaisesRegex(ValueError, "H1"):
            engine.apply_cell_corrections(m, self.db, self.payload(m, code="H1"))

    def test_failed_batch_does_not_mutate_base(self):
        m = self.base()
        original = copy.deepcopy(m)
        payload = self.payload(m)
        payload["cells"].append(dict(payload["cells"][0], col=2, expected_code="D"))
        with self.assertRaisesRegex(ValueError, "原色号|修补前色号"):
            engine.apply_cell_corrections(m, self.db, payload)
        self.assertEqual(m, original)

    def test_duplicate_cell_is_rejected(self):
        m = self.base()
        payload = self.payload(m)
        payload["cells"].append(dict(payload["cells"][0]))
        with self.assertRaisesRegex(ValueError, "重复"):
            engine.apply_cell_corrections(m, self.db, payload)

    def test_reason_is_required(self):
        m = self.base()
        with self.assertRaisesRegex(ValueError, "理由"):
            engine.apply_cell_corrections(m, self.db, self.payload(m, reason=""))

    def test_pattern_preview_matches_repaired_cells_and_empty(self):
        m = self.base()
        fixed = engine.apply_cell_corrections(m, self.db, self.payload(m))
        fixed[1][3]["code"] = "EMPTY"
        preview = engine.render_pattern_preview(fixed, self.dir, scale=3)
        with Image.open(preview) as image:
            self.assertEqual(image.size, (12,6))
            self.assertEqual(image.getpixel((1,1)), (68,34,17,255))
            self.assertEqual(image.getpixel((4,1)), (255,255,255,255))
            self.assertEqual(image.getpixel((10,4))[3], 0)


if __name__ == "__main__":
    unittest.main()
