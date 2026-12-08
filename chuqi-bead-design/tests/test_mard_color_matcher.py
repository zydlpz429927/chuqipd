import unittest
from pathlib import Path
import sys, json
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
from mard_color_matcher import rgb_to_lab, ciede2000, load_palette, nearest_colors

class TestColorEngine(unittest.TestCase):
    def test_ciede2000_reference_pair(self):
        # Sharma et al. supplementary test pair; expected about 2.0425
        a = (50.0, 2.6772, -79.7751)
        b = (50.0, 0.0, -82.7485)
        self.assertAlmostEqual(ciede2000(a,b), 2.0425, places=4)

    def test_lab_neutral(self):
        lab = rgb_to_lab((255,255,255))
        self.assertAlmostEqual(lab[0], 100.0, places=2)
        self.assertAlmostEqual(lab[1], 0.0, places=1)
        self.assertAlmostEqual(lab[2], 0.0, places=1)

    def test_database_only_returns_existing_codes(self):
        root = Path(__file__).resolve().parents[1]
        db = root / "database" / "MARD_221色号数据库_V1.0.json"
        if not db.exists():
            self.skipTest("Skill包未附带数据库JSON")
        palette = load_palette(db)
        self.assertEqual(len(palette), 220)
        result = nearest_colors((255,0,0), palette, top_n=5)
        codes = {x["色号"] for x in json.loads(db.read_text(encoding="utf-8"))["records"]}
        self.assertTrue(all(x["色号"] in codes for x in result))
        self.assertTrue(all("附件数字底色" in x["验证状态"] for x in result))

if __name__ == "__main__":
    unittest.main()
