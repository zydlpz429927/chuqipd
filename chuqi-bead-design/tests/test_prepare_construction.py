import json
from pathlib import Path
from PIL import Image
from random import Random
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules"))
from image_to_bead_matrix import export
from prepare_construction import prepare, review_geometry, split_boards
from review_color_layout import compare_colors, review_colors

FONT = Path("C:/Windows/Fonts/msyh.ttc")
DATABASE = ROOT / "database/MARD_221色号数据库_V1.0.json"


def matrix_for(pattern):
    return [[dict(row=y, col=x, code="F15" if value == "#" else "EMPTY",
                  **({"matched_hex": "#D80B36"} if value == "#" else {}))
             for x, value in enumerate(line, 1)] for y, line in enumerate(pattern, 1)]


class ConstructionPreparation(unittest.TestCase):
    def test_color_review_locates_pairs_surrounded_by_one_color_without_editing(self):
        matrix = matrix_for(["####", "####", "####"])
        for column in (1, 2):
            matrix[1][column].update(code="C21", matched_hex="#BEDDFC")
        summary = review_colors(matrix)
        self.assertEqual(summary["different_color_neighbors"], 6)
        self.assertEqual(summary["small_patches"], [{
            "code": "C21", "cells": [(2, 2), (2, 3)],
            "neighbor_contacts": {"F15": 6}, "surrounded_by_one_color": True,
        }])
        clean = matrix_for(["####", "####", "####"])
        comparison = compare_colors(clean, matrix, review_colors(clean))
        self.assertEqual(comparison["different_color_neighbors_after"], 0)
        self.assertEqual(comparison["changed_cells"], 2)
        self.assertEqual(comparison["changed_empty_or_bead_cells"], 0)
        self.assertEqual(matrix[1][1]["code"], "C21")

    def test_color_comparison_reports_changed_outline_and_checks_dimensions(self):
        matrix = matrix_for(["##", ".#"])
        moved = matrix_for(["##", "#."])
        report = review_colors(moved)
        self.assertEqual(report["different_color_neighbors"], 0)
        self.assertEqual(compare_colors(moved, matrix, report)["changed_empty_or_bead_cells"], 2)
        with self.assertRaisesRegex(ValueError, "同一格数"):
            compare_colors(moved, matrix[:1], report)

    @unittest.skipUnless(FONT.is_file(), "需要实际中文字体进行图形检验")
    def test_highlight_keeps_global_board_positions_and_marks_only_selected_code(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            matrix = matrix_for([".##..", "##.#."])
            matrix[0][2].update(code="C21", matched_hex="#BEDDFC")
            palette = root/"palette.json"
            palette.write_text(json.dumps({"records": [
                {"code": "F15", "source_hex": "#D80B36"},
                {"code": "C21", "source_hex": "#BEDDFC"},
            ]}), encoding="utf-8")
            _, source, _ = export(matrix, root)
            with self.assertRaisesRegex(ValueError, "实际出现在矩阵"):
                prepare(source, palette, root/"unknown", "CQ-TEST",
                        board_size=(2, 2), font=FONT, highlight=["A1"])
            output = root/"boards"
            result = prepare(source, palette, output, "CQ-TEST", board_size=(2, 2),
                             font=FONT, highlight=["C21", "C21"], compare_matrix=source)
            self.assertEqual(result["color_comparison"]["changed_cells"], 0)
            focus, = result["color_highlights"]
            self.assertEqual((focus["board"], focus["beads"], focus["checked_cells"]), ("B01-02", 1, 4))
            with Image.open(output/focus["image"]) as image:
                self.assertEqual(image.getpixel((84, 194)), (190, 221, 252))
                self.assertEqual(image.getpixel((120, 230)), (224, 224, 224))
                self.assertEqual(image.getpixel((120, 194)), (244, 243, 240))
            with Image.open(output/result["boards"][1]["image"]) as image:
                self.assertEqual(image.getpixel((120, 230)), (216, 11, 54))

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
