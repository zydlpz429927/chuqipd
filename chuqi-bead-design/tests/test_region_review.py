import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"modules"))
from image_input import sha256_input
from review_detail_regions import verify_detail_review,write_detail_review


def complete_fixture(path):
    """Mark the intentionally simple synthetic crop records for regression tests."""
    data=json.loads(path.read_text(encoding="utf-8"))
    for region in data["regions"]:
        region.update(status="passed",source_observation="合成固定红色色块",
                      pixel_observation="同位置红色色块逐格一致",
                      difference_observation="合成色块的边界和颜色一致",remaining_issues=[])
    path.write_text(json.dumps(data),encoding="utf-8")
    return data


class RegionReview(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.matrix=[[{"code":"R","matched_hex":"#AB3040"} for _ in range(35)] for _ in range(19)]
        self.artwork=self.root/"source.png"
        Image.new("RGB",(350,190),"#AB3040").save(self.artwork)

    def test_complete_edges_and_unreviewed_or_failed_block(self):
        path=write_detail_review(self.matrix,self.root/"review",artwork=self.artwork)
        with self.assertRaisesRegex(ValueError,"尚未核对"):
            verify_detail_review(path,self.matrix,artwork=self.artwork)
        data=complete_fixture(path)
        self.assertEqual(len(data["regions"]),6)
        self.assertEqual(data["regions"][-1]["region"],[32,16,35,19])
        report=verify_detail_review(path,self.matrix,artwork=self.artwork)
        self.assertEqual(report["covered_cells"],35*19)
        data["regions"][2]["remaining_issues"]=["线条缺失"]
        path.write_text(json.dumps(data),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"待修细节"):
            verify_detail_review(path,self.matrix,artwork=self.artwork)
        data["regions"].pop()
        path.write_text(json.dumps(data),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"漏区"):
            verify_detail_review(path,self.matrix,artwork=self.artwork)

    def test_stale_grid_and_replaced_crop_are_rejected(self):
        path=write_detail_review(self.matrix,self.root/"review",artwork=self.artwork)
        data=complete_fixture(path)
        self.matrix[0][0]={"code":"EMPTY"}
        with self.assertRaisesRegex(ValueError,"最终矩阵"):
            verify_detail_review(path,self.matrix,artwork=self.artwork)
        self.matrix[0][0]={"code":"R","matched_hex":"#AB3040"}
        first=data["regions"][0]
        sheet=path.parent/first["image"]
        with Image.open(sheet) as image:
            changed=image.copy()
        changed.putpixel((30,70),(1,2,3))
        changed.save(sheet)
        first["image_sha256"]=sha256_input(sheet)
        path.write_text(json.dumps(data),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"与本版"):
            verify_detail_review(path,self.matrix,artwork=self.artwork)

    def test_visible_only_checks_all_pixel_tiles_without_original_file(self):
        reference={"reference":"合成聊天图","user_message":"确认"}
        path=write_detail_review(self.matrix,self.root/"visible",visible_reference=reference)
        complete_fixture(path)
        report=verify_detail_review(path,self.matrix,visible_reference=reference)
        self.assertEqual(report["source_access"],"visible_only")
        self.assertEqual(report["covered_cells"],35*19)


if __name__=="__main__":
    unittest.main()
