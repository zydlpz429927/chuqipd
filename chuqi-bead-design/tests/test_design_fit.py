from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"modules"))
from check_design_fit import check_design, review_features


class OriginalDesignFit(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.art = self.root/"original.png"
        self.database = self.root/"palette.json"
        self.database.write_text(json.dumps({"records": [
            {"code": "W", "source_hex": "#FFFFFF"},
            {"code": "R", "source_hex": "#B81132"},
            {"code": "K", "source_hex": "#231D29"},
        ]}), encoding="utf-8")
        design = Image.new("RGBA", (104, 104))
        draw = ImageDraw.Draw(design)
        draw.ellipse((8, 8, 96, 96), fill="#FFFFFF", outline="#231D29", width=3)
        draw.point((40, 36), fill="#B81132")
        draw.rectangle((36, 44, 42, 50), fill="#231D29")
        design.save(self.art)
        self.features = [
            {"name":"额头红点","source_region":[39,35,42,38],"codes":["R"],"min_cells":1},
            {"name":"眼睛","source_region":[36,44,43,51],"codes":["K"],"min_cells":2},
        ]

    def lock(self, size):
        return {"cols":size,"rows":size,"board_cols":size,"board_rows":size,
                "bead_mm":5,"user_message":f"合成测试 {size} 格"}

    def test_lost_feature_at_54_and_preserved_at_104(self):
        smaller = check_design(self.art,self.database,self.lock(54),self.features,self.root/"small")
        larger = check_design(self.art,self.database,self.lock(104),self.features,self.root/"large")
        self.assertEqual(smaller["status"],"needs_revision")
        self.assertTrue(smaller["features"][0]["shortfall"])
        self.assertEqual(smaller["features"][0]["matching_cells"],0)
        self.assertFalse(larger["features"][0]["shortfall"])
        self.assertEqual(larger["status"],"visual_review_required")
        with Image.open(self.root/"small"/smaller["preview"]) as preview:
            self.assertEqual(preview.size,(324,324))

    def test_improved_original_fits_54_without_changing_specifications(self):
        with Image.open(self.art) as raw:
            design = raw.copy()
        ImageDraw.Draw(design).rectangle((39,35,42,38),fill="#B81132")
        design.save(self.art)
        record = check_design(self.art,self.database,self.lock(54),self.features,self.root/"improved")
        self.assertEqual(record["status"],"visual_review_required")
        self.assertGreaterEqual(record["features"][0]["matching_cells"],1)
        self.assertEqual(record["board_lock"]["cols"],54)
        self.assertEqual(record["visual_detail_status"],"not_reviewed")

    def test_preflight_restores_the_observed_color_point_without_resizing_source(self):
        self.features[0]["kind"]="point"
        contents=self.art.read_bytes()
        record=check_design(self.art,self.database,self.lock(54),self.features,self.root/"fine")
        self.assertEqual(record["status"],"visual_review_required")
        self.assertEqual(record["stroke_review"]["restored_cells"],1)
        self.assertEqual(record["features"][0]["matching_cells"],1)
        self.assertEqual(self.art.read_bytes(),contents)
        self.assertTrue((self.root/"fine"/record["stroke_policy"]).is_file())

    def test_adjacent_separate_features_flagged_without_claiming_visual_pass(self):
        matrix = [[{"code":"K"},{"code":"K"},{"code":"W"}]]
        features = [
            {"name":"眉","source_region":[0,0,1,1],"codes":["K"],"min_cells":1,"separate_from":["眼"]},
            {"name":"眼","source_region":[1,0,2,1],"codes":["K"],"min_cells":1},
        ]
        result = review_features(matrix,(3,1),features,{"K","W"})
        self.assertEqual(result[0]["separation_warnings"],["眼"])


if __name__ == "__main__":
    unittest.main()
