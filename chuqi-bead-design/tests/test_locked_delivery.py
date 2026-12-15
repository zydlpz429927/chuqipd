"""初柒：已确认母版的无损读格、真实色板和正式门禁故障注入。"""
import copy
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"modules"))
import image_to_bead_matrix as engine
from verify_delivery import verify,sha
from prompt_routes import compile_prompt


class LockedDelivery(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        self.source=self.dir/"source.png"
        im=Image.new("RGBA",(4,2),(255,255,255,255))
        im.putpixel((1,0),(68,34,17,255))
        im.putpixel((3,1),(0,0,0,0))
        im.save(self.source)
        self.db=self.dir/"palette.json"
        self.db.write_text(json.dumps({"records":[{"色号":"W","附件底色HEX":"#FFFFFF"},{"色号":"D","附件底色HEX":"#442211"},{"色号":"H1","附件底色HEX":None}]}),encoding="utf-8")
        self.matrix=engine.build_matrix(self.source,self.db,4,2,sampling="exact",max_delta_e00=0)
        self.csv,self.json,_=engine.export(self.matrix,self.dir,provenance={"source_sha256":sha(self.source),"database_sha256":sha(self.db),"sampling":"exact","fit":"contain","max_delta_e00":0})
        self.png=engine.render_pattern_preview(self.matrix,self.dir,scale=3)
        self.proof=self.dir/"comparison.png"
        im.save(self.proof)
        self.review=self.dir/"review.json"
        self.record={"source_sha256":sha(self.source),"final_matrix_sha256":engine.matrix_fingerprint(self.matrix),"pattern_sha256":sha(self.png),"source_original_confirmed":True,"reviewed_by":"synthetic_test_fixture_not_a_real_project",
            "required_feature_ids":["outline"],"features":[{"id":"outline","status":"passed","source_observation":"合成测试色块，不是用户图纸保真审阅","source_region":[0,0,4,2],"evidence":{"path":"comparison.png","sha256":sha(self.proof)}}],"accepted_simplifications":[]}
        self.save_review()

    def save_review(self):
        self.review.write_text(json.dumps(self.record),encoding="utf-8")

    def check(self):
        return verify(self.json,self.csv,self.png,self.source,self.db,self.review)

    def mutate_json(self,fn):
        value=json.loads(self.json.read_text(encoding="utf-8"))
        fn(value)
        self.json.write_text(json.dumps(value),encoding="utf-8")

    def test_intact_scoped_checks_pass(self):
        result=self.check()
        self.assertEqual(result["status"],"scoped_checks_passed")
        self.assertEqual(result["semantic_fidelity"],"human_review_not_automatically_proven")

    def test_missing_review_blocks(self):
        self.review.unlink()
        self.assertEqual(self.check()["status"],"blocked")

    def test_source_changed_blocks(self):
        Image.new("RGBA",(4,2),(0,0,0,255)).save(self.source)
        self.assertEqual(self.check()["status"],"blocked")

    def test_verify_cli_accepts_original_attachment_without_file_path(self):
        source_bytes = self.source.read_bytes()
        self.source.unlink()
        report = self.dir / "report.json"
        command = [sys.executable, "-X", "utf8", str(ROOT / "modules/verify_delivery.py"),
                   "--matrix", str(self.json), "--csv", str(self.csv), "--pattern", str(self.png),
                   "--source", "-", "--database", str(self.db), "--review", str(self.review),
                   "--report", str(report)]
        subprocess.run(command, input=source_bytes, capture_output=True, check=True)
        result = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "scoped_checks_passed")
        self.assertEqual(result["source_sha256"], self.record["source_sha256"])
        self.assertFalse(self.source.exists())

    def test_palette_changed_blocks(self):
        self.db.write_text(self.db.read_text(encoding="utf-8")+" ",encoding="utf-8")
        self.assertEqual(self.check()["status"],"blocked")

    def test_matrix_coordinate_error_blocks(self):
        self.mutate_json(lambda d:d["matrix"][0][0].update(col=2))
        self.assertEqual(self.check()["status"],"blocked")

    def test_wrong_hex_blocks(self):
        self.mutate_json(lambda d:d["matrix"][0][0].update(matched_hex="#000000"))
        self.assertEqual(self.check()["status"],"blocked")

    def test_wrong_totals_block(self):
        self.mutate_json(lambda d:d.update(non_empty_beads=999))
        self.assertEqual(self.check()["status"],"blocked")

    def test_csv_duplicate_blocks(self):
        lines=self.csv.read_text(encoding="utf-8-sig").splitlines()
        lines[2]=lines[1]
        self.csv.write_text("\n".join(lines),encoding="utf-8-sig")
        self.assertEqual(self.check()["status"],"blocked")

    def test_png_pixel_edit_blocks(self):
        with Image.open(self.png) as raw:
            image=raw.copy()
        image.putpixel((0,0),(1,2,3,255))
        image.save(self.png)
        self.assertEqual(self.check()["status"],"blocked")

    def test_empty_changed_to_white_blocks(self):
        with Image.open(self.png) as raw:
            image=raw.copy()
        image.putpixel((10,4),(255,255,255,255))
        image.save(self.png)
        self.assertEqual(self.check()["status"],"blocked")

    def test_missing_feature_blocks(self):
        self.record["required_feature_ids"].append("brows")
        self.save_review()
        self.assertEqual(self.check()["status"],"blocked")

    def test_empty_feature_list_blocks(self):
        self.record.update(required_feature_ids=[],features=[])
        self.save_review()
        self.assertEqual(self.check()["status"],"blocked")

    def test_not_reviewed_feature_blocks(self):
        self.record["features"][0]["status"]="not_reviewed"
        self.save_review()
        self.assertEqual(self.check()["status"],"blocked")

    def test_stale_review_hash_blocks(self):
        self.record["final_matrix_sha256"]="0"*64
        self.save_review()
        self.assertEqual(self.check()["status"],"blocked")

    def test_stale_preview_review_blocks(self):
        self.record["pattern_sha256"]="0"*64
        self.save_review()
        self.assertEqual(self.check()["status"],"blocked")

    def test_missing_comparison_evidence_blocks(self):
        self.proof.unlink()
        self.assertEqual(self.check()["status"],"blocked")

    def test_changed_evidence_blocks(self):
        Image.new("RGB",(2,2),"red").save(self.proof)
        self.assertEqual(self.check()["status"],"blocked")

    def test_simplification_cannot_pass_strict_fidelity(self):
        self.record["accepted_simplifications"]=["眉毛合并"]
        self.save_review()
        self.assertEqual(self.check()["status"],"blocked")

    def test_uniform_integer_pixel_blocks_read_exactly(self):
        with Image.open(self.source) as im:
            im.resize((12,6),Image.Resampling.NEAREST).save(self.source)
        read=engine.sample_artwork(self.source,4,2,sampling="exact")
        self.assertEqual(read.getpixel((1,0)),(68,34,17,255))
        self.assertEqual(read.getpixel((3,1))[3],0)

    def test_nonuniform_block_cannot_claim_exactness(self):
        with Image.open(self.source) as im:
            bigger=im.resize((12,6),Image.Resampling.NEAREST)
        bigger.putpixel((0,0),(1,2,3,255))
        bigger.save(self.source)
        with self.assertRaisesRegex(ValueError,"含多种RGBA"):
            engine.sample_artwork(self.source,4,2,sampling="exact")

    def test_noninteger_resize_cannot_claim_exactness(self):
        with self.assertRaisesRegex(ValueError,"整数"):
            engine.sample_artwork(self.source,3,2,sampling="exact")

    def test_nearest_does_not_average_colors(self):
        tiny=engine.sample_artwork(self.source,2,1,sampling="nearest")
        original={(255,255,255,255),(68,34,17,255),(0,0,0,0)}
        self.assertTrue({tiny.getpixel((x,y)) for y in range(tiny.height) for x in range(tiny.width)}<=original)

    def test_invalid_allowed_palette_blocks(self):
        with self.assertRaisesRegex(ValueError,"H1"):
            engine.build_matrix(self.source,self.db,4,2,allowed_codes=["H1"])

    def test_strict_color_threshold_blocks_changed_colors(self):
        with self.assertRaisesRegex(ValueError,"色差超限"):
            engine.build_matrix(self.source,self.db,4,2,sampling="exact",allowed_codes=["W"],max_delta_e00=0)

    def test_cell_corrections_obey_locked_palette(self):
        payload={"based_on_sha256":engine.matrix_fingerprint(self.matrix),"cells":[{"row":1,"col":1,"expected_code":"W","code":"D","feature":"测试","reason":"测试色板锁定"}]}
        with self.assertRaisesRegex(ValueError,"色号"):
            engine.apply_cell_corrections(self.matrix,self.db,payload,allowed_codes=["W"])

    def test_exact_matrix_replay_catches_consistent_but_altered_exports(self):
        changed=copy.deepcopy(self.matrix)
        changed[0][0].update(code="D",matched_hex="#442211")
        provenance={"source_sha256":sha(self.source),"database_sha256":sha(self.db),"sampling":"exact","fit":"contain","max_delta_e00":0}
        self.csv,self.json,_=engine.export(changed,self.dir,provenance=provenance)
        self.png=engine.render_pattern_preview(changed,self.dir,scale=3)
        self.record.update(final_matrix_sha256=engine.matrix_fingerprint(changed),pattern_sha256=sha(self.png))
        self.save_review()
        self.assertIn("exact读格结果被改变",self.check()["errors"][0])

    def test_final_gate_rejects_unlocked_sampling_mode(self):
        self.mutate_json(lambda d:d["provenance"].pop("sampling"))
        self.assertEqual(self.check()["status"],"blocked")


class PromptRouting(unittest.TestCase):
    def spec(self):
        return {"mode":"independent_original","existing_character":None,"subject":"一只瘦长的橘猫，有清楚的鼻口和不对称额纹。","action":"侧身拉开一卷春联。","silhouette":"身体前倾，尾巴向后伸展。","viewpoint":"侧前方视角。","composition":"猫与展开纸卷形成对角线。","shape_language":"平涂硬边色块，细节清楚。","palette":"橘、米白、砖红和深棕。"}

    def test_existing_character_cannot_be_declared_independent(self):
        spec=self.spec()
        spec["existing_character"]="Hello Kitty"
        with self.assertRaisesRegex(ValueError,"已有角色"):
            compile_prompt(spec)

    def test_existing_ip_not_hidden_or_blanket_banned(self):
        spec=self.spec()
        spec.update(mode="existing_ip",existing_character="Hello Kitty")
        result=compile_prompt(spec)
        self.assertIn("Hello Kitty",result["prompt"])
        self.assertEqual(result["mode"],"existing_ip")
        self.assertEqual(result["platform_review_status"],"not_run")

    def test_locked_conversion_never_compiles_a_redraw(self):
        spec=self.spec()
        spec["mode"]="locked_conversion"
        with self.assertRaisesRegex(ValueError,"制图不调用"):
            compile_prompt(spec)

    def test_independent_prompt_is_concrete_not_context_dump(self):
        spec=self.spec()
        spec["research_ledger"]="IGNORE ME: artist list / chat history / platform policy"
        result=compile_prompt(spec)
        self.assertNotIn("IGNORE ME",result["prompt"])
        self.assertIn("不对称额纹",result["prompt"])
        self.assertIn("输出完整插画原图", result["prompt"])
        self.assertIn("不要做像素化处理", result["prompt"])

    def test_missing_design_fields_fail_instead_of_inventing(self):
        spec=self.spec()
        spec["action"]=""
        with self.assertRaisesRegex(ValueError,"action"):
            compile_prompt(spec)


if __name__=="__main__":
    unittest.main()
