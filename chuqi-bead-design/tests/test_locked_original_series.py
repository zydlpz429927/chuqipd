"""回归：锁定原图须保留所有细节色格，多款合图不得重新配色。"""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules"))
from compose_previews import write_previews
from image_to_bead_matrix import PIPELINE_VERSION, build_matrix, export, main, matrix_fingerprint, pattern_pixels
from prepare_construction import prepare
from render_construction import render_construction
from verify_delivery import sha, verify
from review_detail_regions import write_detail_review
from test_region_review import complete_fixture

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

    def test_cli_accepts_locked_rectangle_and_rejects_size_ratio_and_stretch(self):
        spec_file = self.out/"board.json"
        spec = {"cols": 8, "rows": 6, "board_cols": 10, "board_rows": 7,
                "bead_mm": 5, "user_message": "5 mm，用10×7的板，图案做8×6。"}
        spec_file.write_text(json.dumps(spec), encoding="utf-8")
        output = self.out/"result"
        args = ["matrix", "--image", str(self.source), "--database", str(self.database),
                "--out", str(output), "--board-lock", str(spec_file)]
        for flags, message in [
            ([], "原图画布比例"),
            (["--cols", "6", "--rows", "8"], "8×6"),
            (["--fit", "stretch"], "禁止拉伸"),
        ]:
            captured = StringIO()
            with patch("sys.argv", args + flags), redirect_stderr(captured), self.assertRaises(SystemExit):
                main()
            self.assertIn(message, captured.getvalue())
            self.assertFalse(output.exists())
        self.image.crop((0, 0, 8, 6)).resize((96, 72)).save(self.source)
        captured = StringIO()
        with patch("sys.argv", args), redirect_stdout(captured):
            main()
        report = json.loads(captured.getvalue())
        self.assertEqual((report["cols"], report["rows"]), (8, 6))
        matrix_path = Path(report["json"])
        self.assertEqual(json.loads(matrix_path.read_text(encoding="utf-8"))["provenance"]["board_lock"], spec)
        with self.assertRaisesRegex(ValueError, "确认的钉板"):
            prepare(matrix_path, self.database, self.out/"invalid_boards", "CQ-TEST",
                    board_size=(7, 10), font=FONT)

    @unittest.skipUnless(FONT.is_file(),"需要实际中文字体")
    def test_chat_visible_original_allows_construction_without_original_file(self):
        # Only the pixel master is accessible to the program. The original lives in chat.
        lock = {"cols": 8, "rows": 8, "board_cols": 10, "board_rows": 10,
                "bead_mm": 5, "user_message": "用10×10板，做8×8格。"}
        reference = {"reference": "合成测试对话第一张确认图", "user_message": "这张原图确定，继续"}
        lock_path, reference_path = self.out/"lock.json", self.out/"reference.json"
        lock_path.write_text(json.dumps(lock), encoding="utf-8")
        reference_path.write_text(json.dumps(reference), encoding="utf-8")
        args = ["matrix", "--image", str(self.source), "--database", str(self.database),
                "--out", str(self.out), "--board-lock", str(lock_path), "--sampling", "locked",
                "--allowed-codes", *self.palette, "--construction-font", str(FONT)]
        captured = StringIO()
        with patch("sys.argv", args + ["--visible-reference", str(reference_path)]), redirect_stdout(captured):
            main()
        outputs = json.loads(captured.getvalue())
        self.assertEqual(outputs["source_access"], "visible_only")
        pure, chart = Path(outputs["pure_pattern"]), outputs["construction"]["path"]
        with Image.open(pure) as image:
            self.assertEqual(image.size, (8, 8))
        provenance = json.loads(Path(outputs["json"]).read_text(encoding="utf-8"))["provenance"]
        self.assertIsNone(provenance["approved_artwork_sha256"])
        evidence = self.out/"evidence.png"
        self.image.crop((1,2,6,5)).save(evidence)
        review = self.out/"review.json"
        data = {"source_sha256":sha(self.source), "final_matrix_sha256":outputs["matrix_sha256"],
                "pattern_sha256":sha(pure), "source_original_confirmed":True, "reviewed_by":"合成测试",
                "board_lock":lock, "visible_reference":reference,
                "required_feature_ids":["mark"], "features":[{"id":"mark","status":"passed",
                 "source_observation":"聊天原图中的金色、白色和留空","result_observation":"逐一可辨",
                 "source_region":[1,2,6,5],"evidence":{"path":evidence.name,"sha256":sha(evidence)}}]}
        detail=write_detail_review(self.build(),self.out/"detail",visible_reference=reference)
        complete_fixture(detail)
        data["detail_review"]=str(detail)

        def check():
            review.write_text(json.dumps(data), encoding="utf-8")
            return verify(outputs["json"], outputs["csv"], pure, self.source, self.database, review,
                          strict_original=True, construction_path=chart, font_path=FONT)

        report = check()
        self.assertEqual(report["status"], "locked_visual_checks_passed")
        self.assertIn("pixel_master", report["checked_files_sha256"])
        self.assertNotIn("original", report["checked_files_sha256"])
        data["visible_reference"] = {"reference":"其他图", "user_message":"继续"}
        self.assertIn("聊天原图", check()["errors"][0])
        data["visible_reference"] = reference
        data["source_original_confirmed"] = False
        self.assertIn("原图未确认", check()["errors"][0])
        self.assertEqual(prepare(outputs["json"], self.database, self.out/"boards", "CQ-TEST")["source_access"],
                         "visible_only")

    def test_approved_artwork_can_arrive_as_bytes_without_saving(self):
        lock = {"cols": 8, "rows": 8, "board_cols": 8, "board_rows": 8,
                "bead_mm": 5, "user_message": "按8×8做"}
        spec = self.out/"lock.json"
        spec.write_text(json.dumps(lock), encoding="utf-8")
        buffer = BytesIO()
        self.image.resize((64,64)).save(buffer, format="PNG")
        raw = buffer.getvalue()
        args = ["matrix", "--image", str(self.source), "--database", str(self.database),
                "--out", str(self.out), "--board-lock", str(spec), "--sampling", "locked",
                "--approved-artwork", "-", "--allowed-codes", *self.palette]
        captured = StringIO()
        with patch("sys.argv", args), patch("sys.stdin", SimpleNamespace(buffer=BytesIO(raw))), redirect_stdout(captured):
            main()
        outputs = json.loads(captured.getvalue())
        provenance = json.loads(Path(outputs["json"]).read_text(encoding="utf-8"))["provenance"]
        self.assertEqual(provenance["approved_artwork_sha256"], sha(raw))
        self.assertEqual(outputs["source_access"], "image_bytes")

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

        def check(artwork=None):
            return verify(json_path,csv_path,pure,self.source,self.database,review,strict_original=True,
                          construction_path=chart,font_path=FONT,approved_artwork=artwork)

        self.assertEqual(check()["status"],"locked_original_checks_passed")
        provenance["pipeline_version"] = PIPELINE_VERSION
        export(matrix, self.out, provenance=provenance)
        self.assertIn("规格锁定记录", check()["errors"][0])
        artwork = self.out/"approved.png"
        self.image.resize((64, 64)).save(artwork)
        lock = {"cols": 8, "rows": 8, "board_cols": 10, "board_rows": 10,
                "bead_mm": 5, "user_message": "用10×10板，做8×8格。"}
        provenance.update(board_lock=lock, approved_artwork_sha256=sha(artwork))
        export(matrix, self.out, provenance=provenance)
        self.assertIn("已确认的插画原图", check()["errors"][0])
        self.assertIn("插画原图版本不符", check(self.source)["errors"][0])
        self.assertIn("复核记录的规格", check(artwork)["errors"][0])
        review_data.update(board_lock=lock, approved_artwork_sha256=sha(artwork))
        review.write_text(json.dumps(review_data), encoding="utf-8")
        self.assertIn("逐区放大复核记录",check(artwork)["errors"][0])
        detail=write_detail_review(matrix,self.out/"detail",artwork=artwork)
        complete_fixture(detail)
        review_data["detail_review"]=str(detail)
        review.write_text(json.dumps(review_data),encoding="utf-8")
        self.assertEqual(check(artwork)["status"], "locked_original_checks_passed")
        with Image.open(chart) as raw:
            changed=raw.copy()
        changed.putpixel((85,195),(1,2,3))
        changed.save(chart)
        self.assertIn("第1行第1列",check(artwork)["errors"][0])
        provenance["sampling"]="exact"
        export(matrix,self.out,provenance=provenance)
        self.assertIn("一比一正式交付要求locked原图",check()["errors"][0])


if __name__ == "__main__":
    unittest.main()
