import unittest, tempfile, json
from pathlib import Path
from PIL import Image
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"modules"))
from image_to_bead_matrix import build_matrix, summarize, export
class TestMatrix(unittest.TestCase):
    def test_exact_dimensions_and_empty(self):
        db=ROOT/"database"/"MARD_221色号数据库_V1.0.json"
        if not db.exists(): self.skipTest("missing DB")
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"source.png"
            im=Image.new("RGBA",(8,8),(255,0,0,255))
            [(im.putpixel((x,y),(0,0,0,0))) for y in range(2) for x in range(2)]
            im.save(p)
            m=build_matrix(p,db,4,4)
            self.assertEqual(len(m),4)
            self.assertTrue(all(len(r)==4 for r in m))
            self.assertEqual(m[0][0]["code"],"EMPTY")
            self.assertEqual(sum(summarize(m).values()),15)
            csvp,jsonp,counts=export(m,td)
            payload=json.loads(jsonp.read_text(encoding="utf-8"))
            self.assertEqual(payload["rows"],4)
            self.assertEqual(payload["cols"],4)
            self.assertEqual(payload["non_empty_beads"],15)
if __name__=="__main__": unittest.main()
