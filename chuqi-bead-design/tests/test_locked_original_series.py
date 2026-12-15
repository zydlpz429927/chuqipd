"""回归：锁定原图须保留所有细节色格，多款合图不得重新配色。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules"))
from compose_previews import write_previews
from image_to_bead_matrix import build_matrix, export, matrix_fingerprint, pattern_pixels
from render_construction import render_construction
from verify_delivery import sha, verify

FONT = Path("C:/Windows/Fonts/msyh.ttc")


class LockedOriginalSeries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.source = self.out / "sample.png"
        self.database = self.out / "mard.json"
        self.palette = {"R":(170,20,40), "Y":(250,180,35), "W":(255,255,255)}
        self.database.write_text(json.dumps({"records":[{"code":code,"source_hex":bytes(rgb).hex()}
                                for code,rgb in self.palette.items()]}), encoding="utf-8")
        self.image = Image.new("RGBA",(8,8),self.palette["R"]+(255,))
        self.image.putpixel((2,3),self.palette["Y"]+(255,))
        self.image.putpixel((3,3),self.palette["W"]+(255,))
        self.image.putpixel((4,3),(0,0,0,0))
        self.image.save(self.source)

    def build(self, codes=None):
        return build_matrix(self.source,self.database,8,8,sampling="locked",
                            allowed_codes=list(self.palette) if codes is None else codes)

    def test_one_cell_detail_white_and_empty_survive(self):
        matrix=self.build()
        self.assertEqual([c["code"] for c in matrix[3][2:5]],["Y","W","EMPTY"])
        self.assertEqual(pattern_pixels(matrix).tobytes(),self.image.tobytes())

    def test_close_but_unlisted_color_is_blocked(self):
        self.image.putpixel((2,3),(250,180,34,255))
        self.image.save(self.source)
        with self.assertRaisesRegex(ValueError,"第4行第3列锁定色板没有该RGB"):
            self.build()

    def test_semitransparent_detail_is_blocked(self):
        self.image.putpixel((2,3),self.palette["Y"]+(127,))
        self.image.save(self.source)
        with self.assertRaisesRegex(ValueError,"半透明"):
            self.build()

    def test_ambiguous_code_requires_explicit_choice(self):
        data=json.loads(self.database.read_text(encoding="utf-8"))
        data["records"].append({"code":"Y2","source_hex":bytes(self.palette["Y"]).hex()})
        self.database.write_text(json.dumps(data),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"对应多个锁定色号"):
            self.build(["R","W","Y","Y2"])
        self.assertEqual(self.build(["R","W","Y2"])[3][2]["code"],"Y2")

    @unittest.skipUnless(FONT.is_file(),"需要实际中文字体")
    def test_composite_keeps_native_patches_and_transparent_gap(self):
        spec=self.out/"layout.json"
        parts=[{"name":name,"source":self.source.name,"cols":8,"rows":8} for name in ("甲","乙")]
        config={"parts":parts,"allowed_codes":list(self.palette),"gap":3}
        spec.write_text(json.dumps(config),encoding="utf-8")
        target=self.out/"series"
        report=write_previews(spec,self.database,target,FONT)
        with Image.open(target/"初柒_系列_透明合图.png") as combined:
            self.assertEqual(combined.size,(19,8))
            for item in report["parts"]:
                x,y=item["x"],item["y"]
                self.assertEqual(combined.crop((x,y,x+8,y+8)).tobytes(),self.image.tobytes())
            self.assertIsNone(combined.crop((8,0,11,8)).getbbox())
        config["allowed_codes"].remove("Y")
        spec.write_text(json.dumps(config),encoding="utf-8")
        rejected=self.out/"invalid"
        with self.assertRaisesRegex(ValueError,"没有该RGB"):
            write_previews(spec,self.database,rejected,FONT)
        self.assertFalse(rejected.exists())

    @unittest.skipUnless(FONT.is_file(),"需要实际中文字体")
    def test_strict_gate_checks_original_and_numbered_png(self):
        matrix=self.build()
        palette=list(self.palette)
        provenance={"source_sha256":sha(self.source),"database_sha256":sha(self.database),
                    "fit":"contain","sampling":"locked","allowed_codes":palette}
        csv_path,json_path,_=export(matrix,self.out,provenance=provenance)
        pure=self.out/"pure.png"
        pattern_pixels(matrix).save(pure)
        chart=self.out/"chart.png"
        render_construction(matrix,chart,FONT,"TEST","合成回归")
        evidence=self.out/"evidence.png"
        self.image.crop((1,2,6,5)).save(evidence)
        review=self.out/"review.json"
        review_data={"source_sha256":sha(self.source),"final_matrix_sha256":matrix_fingerprint(matrix),
                     "pattern_sha256":sha(pure),"source_original_confirmed":True,"reviewed_by":"合成测试",
                     "required_feature_ids":["mark"],"features":[{"id":"mark","status":"passed",
                     "source_observation":"单格金色旁边是白豆与留空","result_observation":"三格逐一对应",
                     "source_region":[1,2,6,5],"evidence":{"path":evidence.name,"sha256":sha(evidence)}}]}
        review.write_text(json.dumps(review_data),encoding="utf-8")

        def check():
            return verify(json_path,csv_path,pure,self.source,self.database,review,strict_original=True,
                          construction_path=chart,font_path=FONT)

        self.assertEqual(check()["status"],"locked_original_checks_passed")
        with Image.open(chart) as raw:
            changed=raw.copy()
        changed.putpixel((85,195),(1,2,3))
        changed.save(chart)
        self.assertIn("第1行第1列",check()["errors"][0])
        provenance["sampling"]="exact"
        export(matrix,self.out,provenance=provenance)
        self.assertIn("一比一正式交付要求locked原图",check()["errors"][0])


if __name__ == "__main__":
    unittest.main()
