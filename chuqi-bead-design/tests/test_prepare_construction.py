import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules"))
from image_to_bead_matrix import export
from prepare_construction import prepare, review_geometry, split_boards

FONT = Path("C:/Windows/Fonts/msyh.ttc")
DATABASE = ROOT / "database/MARD_221色号数据库_V1.0.json"


def matrix_for(pattern):
    return [[dict(row=y, col=x, code="F15" if value == "#" else "EMPTY",
                  **({"matched_hex": "#D80B36"} if value == "#" else {}))
             for x, value in enumerate(line, 1)] for y, line in enumerate(pattern, 1)]


class ConstructionPreparation(unittest.TestCase):
    def test_diagonal_contacts_and_one_bead_join(self):
        report = review_geometry(matrix_for(["###.", "...#", "#..."]))
        self.assertEqual(report["component_count"], 3)
        self.assertEqual(report["isolated_beads"], [(2, 4), (3, 1)])
        self.assertEqual(report["single_bead_joins"], [(1, 2)])

    def test_join_detection_agrees_with_removing_cells(self):
        random = Random(132)
        for _ in range(40):
            matrix = matrix_for(["".join(random.choice("##.") for _ in range(6)) for _ in range(5)])
            report = review_geometry(matrix)
            removed_joins = []
            for y, row in enumerate(matrix, 1):
                for x, cell in enumerate(row, 1):
                    if cell["code"] != "EMPTY":
                        cell["code"] = "EMPTY"
                        if review_geometry(matrix)["component_count"] > report["component_count"]:
                            removed_joins.append((y, x))
                        cell["code"] = "F15"
            self.assertEqual(report["single_bead_joins"], removed_joins)

    def test_split_covers_each_position_once_with_original_codes(self):
        matrix = matrix_for(["##.#.", ".....", "#.#.#"])
        boards = list(split_boards(matrix, 2, 2))
        self.assertEqual(len(boards), 6)
        self.assertEqual(boards[-1][0]["row_range"], [3, 3])
        self.assertEqual(boards[-1][0]["col_range"], [5, 5])
        restored = {(c["row"], c["col"]): c["code"] for _, cells in boards for row in cells for c in row}
        self.assertEqual(restored, {(c["row"], c["col"]): c["code"] for row in matrix for c in row})
        self.assertEqual(sum(len(row) for _, cells in boards for row in cells), 15)

    def test_rejects_unknown_color_even_with_matching_fingerprint(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            matrix = matrix_for(["#"])
            matrix[0][0]["code"] = "H1"
            _, source, _ = export(matrix, root)
            with self.assertRaisesRegex(ValueError, "色号或色值"):
                prepare(source, DATABASE, root/"output", "CQ-TEST")
            self.assertFalse((root/"output").exists())

    @unittest.skipUnless(FONT.is_file(), "需要实际中文字体进行图形检验")
    def test_exports_and_checks_partial_boards_and_pdf(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            palette = root/"palette.json"
            palette.write_text(json.dumps({"records": [{"code": "F15", "source_hex": "#D80B36"}]}),
                               encoding="utf-8")
            matrix = matrix_for(["##.", "..#", ".##"])
            _, source, _ = export(matrix, root)
            output = root/"boards"
            result = prepare(source, palette, output, "CQ-TEST", board_size=(2, 2), font=FONT, pdf=True)
            self.assertEqual([board["beads"] for board in result["boards"]], [2, 1, 1, 1])
            self.assertEqual(sum(board["checked_cells"] for board in result["boards"]), 9)
            self.assertTrue((output/result["overview"]).is_file())
            self.assertTrue((output/result["pdf"]).read_bytes().startswith(b"%PDF-"))
            self.assertFalse(result["pdf_is_life_size"])
            with self.assertRaisesRegex(ValueError, "避免覆盖"):
                prepare(source, palette, output, "CQ-TEST")
