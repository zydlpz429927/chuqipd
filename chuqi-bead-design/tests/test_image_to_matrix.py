import unittest, tempfile, json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
from PIL import Image, features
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

    def test_binary_attachment_matches_same_image_file(self):
        db = ROOT / "database/MARD_221色号数据库_V1.0.json"
        with tempfile.TemporaryDirectory() as td:
            for fmt in ("PNG", "JPEG", "WEBP"):
                if fmt == "WEBP" and not features.check("webp"):
                    continue
                with self.subTest(format=fmt):
                    storage = BytesIO()
                    Image.new("RGB", (4, 6), (125, 27, 60)).save(storage, format=fmt)
                    raw = storage.getvalue()
                    source = Path(td) / f"source.{fmt.lower()}"
                    source.write_bytes(raw)
                    for sampling in ("box", "palette_vote"):
                        self.assertEqual(build_matrix(source, db, 3, 4, sampling=sampling),
                                         build_matrix(raw, db, 3, 4, sampling=sampling))

    @unittest.skipUnless(features.check("webp"), "Pillow需有WebP解码支持")
    def test_cli_reads_original_webp_stream_and_binds_its_bytes(self):
        db = ROOT / "database/MARD_221色号数据库_V1.0.json"
        storage = BytesIO()
        source = Image.new("RGBA", (4, 6), (125, 27, 60, 255))
        source.putpixel((0, 0), (0, 0, 0, 0))
        source.save(storage, format="WEBP", lossless=True)
        raw = storage.getvalue()
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "output"
            command = [sys.executable, "-X", "utf8", str(ROOT / "modules/image_to_bead_matrix.py"),
                       "--image", "-", "--database", str(db), "--cols", "4", "--rows", "6",
                       "--sampling", "palette_vote", "--out", str(output)]
            result = subprocess.run(command, input=raw, capture_output=True, check=True)
            produced = json.loads(result.stdout)
            matrix = json.loads(Path(produced["json"]).read_text(encoding="utf-8"))
            self.assertEqual(matrix["provenance"]["source_sha256"], sha256(raw).hexdigest())
            self.assertEqual(matrix["non_empty_beads"], 23)
            self.assertEqual(matrix["matrix"][0][0]["code"], "EMPTY")
            self.assertEqual(list(Path(td).iterdir()), [output])

    def test_cli_refuses_empty_or_invalid_attachment_without_outputs(self):
        db = ROOT / "database/MARD_221色号数据库_V1.0.json"
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "output"
            command = [sys.executable, "-X", "utf8", str(ROOT / "modules/image_to_bead_matrix.py"),
                       "--image", "-", "--database", str(db), "--cols", "1", "--rows", "1",
                       "--out", str(output)]
            for raw in (b"", b"only attachment metadata"):
                with self.subTest(content=raw):
                    result = subprocess.run(command, input=raw, capture_output=True)
                    self.assertEqual(result.returncode, 2)
                    self.assertFalse(output.exists())

if __name__=="__main__": unittest.main()
