from pathlib import Path
import copy
import json
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"modules"))
from native_pixel_art import draft_matrix,replace_regions,write_native_art
from image_to_bead_matrix import build_matrix,matrix_fingerprint
from render_pixel_art import verify_grid_art
from render_construction import render_construction,verify_construction


class NativePixelArt(unittest.TestCase):
    def setUp(self):
        temporary=TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.palette=self.root/"palette.json"
        self.palette.write_text(json.dumps({"records":[
            {"code":"W","source_hex":"#FFFFFF"},{"code":"R","source_hex":"#DD3152"},
            {"code":"K","source_hex":"#342322"}]}),encoding="utf-8")
        self.matrix=draft_matrix([". K K .","K W R K","K R W K",". K K ."],self.palette)
        self.lock={"cols":4,"rows":4,"board_cols":4,"board_rows":4,"bead_mm":5,"user_message":"4×4 合成测试"}
        self.source=self.root/"artwork.png"
        Image.new("RGB",(80,80),"#FFFFFF").save(self.source)

    def test_native_draft_grid_and_locked_pattern_share_every_code(self):
        report=write_native_art(self.matrix,self.palette,self.lock,self.root/"draft",artwork=self.source)
        self.assertEqual(report["grid_preview"]["checked_cells"],16)
        with Image.open(report["native"]) as image:
            self.assertEqual(image.size,(4,4))
            self.assertEqual(image.getpixel((0,0)),(0,0,0,0))
            self.assertEqual(image.getpixel((1,1)),(255,255,255,255))
        restored=build_matrix(report["native"],self.palette,4,4,sampling="locked",allowed_codes=["W","K","R"])
        self.assertEqual(matrix_fingerprint(restored),matrix_fingerprint(self.matrix))
        font=Path("C:/Windows/Fonts/msyh.ttc")
        if font.is_file():
            chart=self.root/"chart.png"
            layout=render_construction(restored,chart,font,"TEST","测试")
            self.assertEqual(verify_construction(restored,chart,layout,font)["checked_cells"],16)
        with Image.open(report["grid_preview"]["path"]) as im:
            bad=im.copy()
        geometry=report["grid_preview"]
        bad.putpixel((geometry["left"]+3,geometry["top"]+3),(0,0,0))
        bad.save(geometry["path"])
        with self.assertRaisesRegex(ValueError,"底色不一致"):
            verify_grid_art(self.matrix,geometry["path"],geometry)

    def test_rectangle_patch_exact_coordinates_and_other_cells(self):
        patch={"based_on_sha256":matrix_fingerprint(self.matrix),"regions":[{
            "name":"中间色块","reason":"合成测试：中间一格改色",
            "row":2,"col":2,"expected":["W R","R W"],"cells":["R R","R W"],
        }]}
        repaired=replace_regions(self.matrix,self.palette,patch)
        changed=[(y,x) for y,row in enumerate(self.matrix) for x,cell in enumerate(row)
                 if repaired[y][x]["code"]!=cell["code"]]
        self.assertEqual(changed,[(1,1)])
        with self.assertRaisesRegex(ValueError,"版本不符"):
            replace_regions(repaired,self.palette,patch)
        incorrect=copy.deepcopy(patch)
        incorrect["regions"][0]["expected"]=["K R","R W"]
        with self.assertRaisesRegex(ValueError,"原色格不一致"):
            replace_regions(self.matrix,self.palette,incorrect)

    def test_unknown_colors_and_wrong_board_are_blocked(self):
        with self.assertRaisesRegex(ValueError,"无真实色值"):
            draft_matrix(["K H1"],self.palette)
        with self.assertRaisesRegex(ValueError,"已确认"):
            write_native_art(self.matrix,self.palette,{**self.lock,"cols":5},self.root/"bad",artwork=self.source)
        with self.assertRaisesRegex(ValueError,"锁定色板"):
            write_native_art(self.matrix,self.palette,self.lock,self.root/"bad",artwork=self.source,allowed_codes=["W","K"])
        self.assertFalse((self.root/"bad").exists())


if __name__=="__main__":
    unittest.main()
