"""Review bead geometry and split an existing matrix for the user's physical boards."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont, ImageOps

from board_spec import require_board_lock
from image_input import sha256_input
from image_to_bead_matrix import PIPELINE_VERSION, matrix_fingerprint, pattern_pixels, summarize
from mard_color_matcher import hex_to_rgb, load_palette
from render_construction import render_construction, verify_construction
from review_color_layout import compare_colors, review_colors


def load_matrix(path, database):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    matrix = data["matrix"]
    rows, cols = data["rows"], data["cols"]
    if type(rows) is not int or type(cols) is not int or min(rows, cols) < 1:
        raise ValueError("矩阵行列数必须为正整数")
    if (not isinstance(matrix, list) or len(matrix) != rows or
        any(not isinstance(row, list) or len(row) != cols for row in matrix)):
        raise ValueError("矩阵与已记录的行列数不一致")
    raw_database = Path(database).read_bytes()
    expected = data.get("provenance", {}).get("database_sha256")
    if expected and expected != hashlib.sha256(raw_database).hexdigest():
        raise ValueError("色卡与最终矩阵使用的版本不一致")
    palette = {color["code"]: hex_to_rgb(color["hex"]) for color in load_palette(database)}
    for y, row in enumerate(matrix, 1):
        for x, cell in enumerate(row, 1):
            if (not isinstance(cell, dict) or type(cell.get("row")) is not int or
                type(cell.get("col")) is not int or (cell["row"], cell["col"]) != (y, x)):
                raise ValueError(f"矩阵坐标不一致：第{y}行第{x}列")
            if cell["code"] == "EMPTY":
                if cell.get("matched_hex"):
                    raise ValueError(f"第{y}行第{x}列的留空格带有色值")
            elif (cell["code"] not in palette or
                  palette[cell["code"]] != hex_to_rgb(cell.get("matched_hex") or "")):
                raise ValueError(f"第{y}行第{x}列的色号或色值与色卡不一致")
    fingerprint = matrix_fingerprint(matrix)
    if data.get("matrix_sha256") != fingerprint:
        raise ValueError("矩阵指纹不一致，请从最终母版重新导出")
    if data.get("color_counts") != summarize(matrix):
        raise ValueError("材料用量与最终矩阵不一致")
    return matrix, fingerprint, data.get("provenance", {})


def review_geometry(matrix):
    occupied = {(y, x) for y, row in enumerate(matrix, 1)
                for x, cell in enumerate(row, 1) if cell["code"] != "EMPTY"}

    def neighbors(point):
        y, x = point
        return (p for p in ((y-1, x), (y, x-1), (y, x+1), (y+1, x)) if p in occupied)

    discovered, lowest, bridges = {}, {}, set()
    groups = []
    for root in sorted(occupied):
        if root in discovered:
            continue
        group = [root]
        root_children = 0
        discovered[root] = lowest[root] = len(discovered)
        stack = [(root, neighbors(root))]
        # Iterative DFS. A child with no way around its parent marks a one-cell join.
        while stack:
            node, adjacent = stack[-1]
            parent = stack[-2][0] if len(stack) > 1 else None
            child = next(adjacent, None)
            if child is None:
                stack.pop()
                if parent is not None:
                    lowest[parent] = min(lowest[parent], lowest[node])
                    if parent != root and lowest[node] >= discovered[parent]:
                        bridges.add(parent)
            elif child not in discovered:
                if node == root:
                    root_children += 1
                group.append(child)
                discovered[child] = lowest[child] = len(discovered)
                stack.append((child, neighbors(child)))
            elif child != parent:
                lowest[node] = min(lowest[node], discovered[child])
        if root_children > 1:
            bridges.add(root)
        ys, xs = zip(*group)
        groups.append({"beads": len(group), "first_cell": root,
                       "bounds": [min(ys), min(xs), max(ys), max(xs)]})

    return {
        "beads": len(occupied), "component_count": len(groups), "components": groups,
        "isolated_beads": [group["first_cell"] for group in groups if group["beads"] == 1],
        "single_bead_joins": sorted(bridges), "physical_test": "not_run",
    }


def split_boards(matrix, board_cols, board_rows):
    if any(type(size) is not int or size < 1 for size in (board_cols, board_rows)):
        raise ValueError("请提供钉板实际列数与行数")
    rows, cols = len(matrix), len(matrix[0])
    for board_y, top in enumerate(range(0, rows, board_rows), 1):
        for board_x, left in enumerate(range(0, cols, board_cols), 1):
            end_row, end_col = min(top + board_rows, rows), min(left + board_cols, cols)
            board = {"id": f"B{board_y:02d}-{board_x:02d}", "board_row": board_y,
                     "board_col": board_x, "row_range": [top + 1, end_row],
                     "col_range": [left + 1, end_col]}
            yield board, [row[left:end_col] for row in matrix[top:end_row]]


def make_board_overview(matrix, boards, path, font_path, work_id):
    rows, cols = len(matrix), len(matrix[0])
    artwork = pattern_pixels(matrix)
    size = ImageOps.contain(artwork, (900, 900)).size
    artwork = artwork.resize(size, Image.Resampling.NEAREST)
    offset_x, offset_y = 60, 130
    image = Image.new("RGB", (1020, size[1] + 240), "#FFFDF9")
    image.paste(artwork, (offset_x, offset_y), artwork)
    draw = ImageDraw.Draw(image)
    large = ImageFont.truetype(str(font_path), 32)
    label = ImageFont.truetype(str(font_path), 17)
    draw.text((60, 28), f"初柒 CHU QI / {work_id} / 拼板总览", fill="#583045", font=large)
    draw.text((60, 78), "各板按编号摆放。坐标与总图一致，方向保持不变。", fill="#583045", font=label)
    for board in boards:
        first_row, last_row = board["row_range"]
        first_col, last_col = board["col_range"]
        x = offset_x + round((first_col-1)*size[0]/cols)
        y = offset_y + round((first_row-1)*size[1]/rows)
        right = offset_x + round(last_col*size[0]/cols)
        bottom = offset_y + round(last_row*size[1]/rows)
        draw.rectangle((x,y,right,bottom), outline="#583045", width=2)
        if right-x >= 52 and bottom-y >= 23:
            draw.rectangle((x+2,y+2,x+52,y+21), fill="#FFFDF9")
            draw.text((x+4,y+3), board["id"], fill="#583045", font=label)
    draw.text((60, size[1]+155), "初柒制图 · 账号117148516 · 未经授权禁止转载、搬运及商用",
              fill="#583045", font=label)
    image.save(path)


def write_reference_pdf(paths, geometry, output):
    page_size, dpi, margin = (1240, 1754), 150, 50
    available = tuple(size - 2*margin for size in page_size)
    pages = []
    for path, layout in zip(paths, geometry):
        with Image.open(path) as raw:
            if layout and layout["cell"] * min(available[0]/raw.width, available[1]/raw.height) < 18:
                raise ValueError("该板在A4上字号过小，请先使用分板PNG或另选适合的大幅面打印")
            print_image = ImageOps.contain(raw.convert("RGB"), available, Image.Resampling.LANCZOS)
        page = Image.new("RGB", page_size, "white")
        page.paste(print_image, ((page.width-print_image.width)//2, margin))
        pages.append(page)
    pages[0].save(output, "PDF", resolution=dpi, save_all=True, append_images=pages[1:], quality=95)


def prepare(matrix_path, database, output, work_id, *, board_size=None, font=None,
            pdf=False, original=False, review_report=None, compare_matrix=None,
            highlight=()):
    matrix, fingerprint, provenance = load_matrix(matrix_path, database)
    board_lock = None
    if "board_lock" in provenance or "visible_reference" in provenance or (
        original and provenance.get("pipeline_version") in ("6.1", "6.2", "6.4", "6.5", PIPELINE_VERSION)
    ):
        board_lock = require_board_lock(provenance.get("board_lock"), len(matrix[0]), len(matrix))
        if board_size is not None and tuple(board_size) != (board_lock["board_cols"], board_lock["board_rows"]):
            raise ValueError("分板必须使用已确认的钉板格数和方向")
    counts = summarize(matrix)
    if not counts:
        raise ValueError("图纸没有实体豆格")
    if (board_size is None) != (font is None) or (pdf and board_size is None):
        raise ValueError("分板需要同时提供钉板行列和中文字体，A4需分板资料")
    highlight = tuple(dict.fromkeys(highlight))
    if highlight and board_size is None:
        raise ValueError("单色照拼图需要钉板规格和中文字体")
    if set(highlight) - counts.keys():
        raise ValueError("选择的单色照拼色号必须实际出现在矩阵中")
    if board_size and provenance.get("stroke_policy"):
        from stroke_projection import stroke_summary
        if stroke_summary(matrix)["conflicts"]:
            raise ValueError("细线抢格尚未解决，请先核对像素稿再分板")
    if board_size and provenance.get("sampling") == 'palette_vote':
        from source_grounded import source_mixing
        if source_mixing(matrix, matrix)['needs_pixel_approval']:
            report = json.loads(Path(review_report).read_text(encoding='utf-8')) if review_report else {}
            if (report.get('status') != 'scoped_checks_passed'
                or report.get('matrix_file_sha256') != sha256_input(matrix_path)
                or report.get('matrix_sha256') != fingerprint):
                raise ValueError('本版仍需像素稿确认，请提供通过复核的同版报告后再分板')
    if board_size and provenance.get("pipeline_version") in ("6.5",PIPELINE_VERSION):
        approved = json.loads(Path(review_report).read_text(encoding="utf-8")) if review_report else {}
        if (approved.get("status") not in ("scoped_checks_passed","locked_original_checks_passed","locked_visual_checks_passed")
                or approved.get("matrix_file_sha256") != sha256_input(matrix_path)
                or approved.get("matrix_sha256") != fingerprint
                or approved.get("detail_review",{}).get("status") != "all_regions_reviewed"):
            raise ValueError("分板前请先完成同版逐区放大核对并提供正式复核报告")
    if not work_id or any(char in work_id for char in '<>:"/\\|?*') or work_id in (".", ".."):
        raise ValueError("请提供可用于文件名的作品编号")
    output = Path(output)
    if output.exists():
        raise ValueError("请使用新的输出目录，避免覆盖旧版本")
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {"brand": "初柒 CHU QI", "account": "117148516", "work_id": work_id,
              "matrix_sha256": fingerprint, "rows": len(matrix), "cols": len(matrix[0]),
              "color_counts": counts, "geometry": review_geometry(matrix),
              "color_layout": review_colors(matrix)}
    if board_lock is not None:
        report["board_lock"] = board_lock
    if "visible_reference" in provenance:
        from image_input import require_visible_reference
        report.update(source_access="visible_only",
                      visible_reference=require_visible_reference(provenance["visible_reference"]))
    if compare_matrix is not None:
        baseline, baseline_fingerprint, _ = load_matrix(compare_matrix, database)
        report["color_comparison"] = {
            "baseline_matrix_sha256": baseline_fingerprint,
            **compare_colors(matrix, baseline, report["color_layout"]),
        }
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)/"ready"
        stage.mkdir()
        if board_size:
            board_records, image_paths, layouts, highlights = [], [], [], []
            totals = Counter()
            for board, cells in split_boards(matrix, *board_size):
                board_counts = summarize(cells)
                totals.update(board_counts)
                name = f"{work_id}_初柒_{board['id']}_施工图.png"
                png = stage/name
                rows, cols = board["row_range"], board["col_range"]
                title = f"{board['id']}｜总图第 {rows[0]}–{rows[1]} 行、第 {cols[0]}–{cols[1]} 列"
                layout = render_construction(cells, png, font, work_id, title, status_label="按坐标摆豆",
                                             row_start=rows[0], col_start=cols[0],
                                             color_counts=board_counts, original=original)
                checked = verify_construction(cells, png, layout, font)["checked_cells"]
                board_records.append({**board, "image": name, "color_counts": board_counts,
                                      "beads": sum(board_counts.values()), "checked_cells": checked})
                image_paths.append(png)
                layouts.append(layout)
                for code in highlight:
                    if code not in board_counts:
                        continue
                    target = f"{work_id}_初柒_{board['id']}_{code}_照拼.png"
                    focus = render_construction(
                        cells, stage/target, font, work_id, title,
                        status_label=f"照拼 {code}",
                        row_start=rows[0], col_start=cols[0],
                        color_counts={code: board_counts[code]}, original=original, focus_code=code)
                    focus_checked = verify_construction(cells, stage/target, focus, font)["checked_cells"]
                    highlights.append({"board": board["id"], "code": code, "beads": board_counts[code],
                                       "image": target, "checked_cells": focus_checked})
            if totals != Counter(counts) or sum(b["checked_cells"] for b in board_records)!=len(matrix)*len(matrix[0]):
                raise ValueError("分板总格数或用量与最终矩阵不一致")
            overview = stage/f"{work_id}_初柒_拼板总览.png"
            make_board_overview(matrix, board_records, overview, font, work_id)
            report.update(board_cols=board_size[0], board_rows=board_size[1],
                          boards=board_records, overview=overview.name)
            if highlight:
                report["color_highlights"] = highlights
            if pdf:
                name = f"{work_id}_初柒_A4按坐标施工.pdf"
                write_reference_pdf([overview, *image_paths], [None, *layouts], stage/name)
                report.update(pdf=name, pdf_is_life_size=False)
        report_name = f"{work_id}_初柒_复核与分板.json"
        output.mkdir()
        created = []
        try:
            for path in sorted(stage.iterdir()):
                target = output/path.name
                created.append(target)
                copyfile(path, target)
            report_path = output/report_name
            created.append(report_path)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        except OSError:
            for path in created:
                path.unlink(missing_ok=True)
            output.rmdir()
            raise
    return report


def main():
    parser = argparse.ArgumentParser(description="初柒：核对矩阵连接和按实体钉板分区")
    for name in ("matrix", "database", "work-id", "out"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--board", nargs=2, type=int, metavar=("COLS", "ROWS"))
    parser.add_argument("--font", help="中文字体文件")
    parser.add_argument("--pdf", action="store_true", help="输出可按坐标阅读的A4参考PDF")
    parser.add_argument("--original", action="store_true", help="仅独立原创可用初柒原创字样")
    parser.add_argument("--review-report", help="高混色情况下，由 verify_delivery 生成的同版复核报告")
    parser.add_argument("--compare-matrix", help="可选同尺寸修改前的矩阵")
    parser.add_argument("--highlight", nargs="+", default=(), metavar="CODE",
                        help="给指定的在用色号输出逐板照拼辅助图")
    args = parser.parse_args()
    try:
        report = prepare(args.matrix, args.database, args.out, args.work_id,
                         board_size=args.board, font=args.font, pdf=args.pdf, original=args.original,
                         review_report=args.review_report, compare_matrix=args.compare_matrix,
                         highlight=args.highlight)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
