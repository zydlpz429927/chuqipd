"""Internal test conversion of an illustration at its confirmed bead dimensions."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

from board_spec import check_canvas, require_board_lock
from image_input import image_argument, open_image, sha256_input
from image_to_bead_matrix import matrix_fingerprint, pattern_pixels
from mard_color_matcher import load_palette, nearest_colors
from prepare_construction import review_geometry
from review_color_layout import review_colors
from review_detail_regions import write_detail_review
from source_grounded import empty_mask, source_mixing, voted_matrix
from stroke_projection import stroke_summary
from uniform_source import source_box


def select_stroke_policy(image, palette, features, background):
    """Use a declared stroke's seed or locate its observed color in its own source region."""
    if not isinstance(features, list):
        return None
    regions = []
    source = transparent = None
    available = {entry["code"]:entry for entry in palette}
    for feature in features:
        if not isinstance(feature, dict):
            continue
        region = {key:feature[key] for key in ("name","source_region","seed","reference_pixel","max_delta_e00") if key in feature}
        if feature.get("seed") is not None:
            regions.append(region)
            continue
        if feature.get("kind") not in ("line","point"):
            continue
        targets = [available[code]["rgb"] for code in feature.get("codes",[]) if code in available]
        if not targets:
            continue
        if source is None:
            with open_image(image) as raw:
                source = raw.convert("RGBA")
            transparent = empty_mask(source,background)
        left,top,right,bottom = source_box(feature.get("source_region"),source.size)
        pixels = source.load()
        empty = transparent.load()
        def distance(position):
            rgb = pixels[position][:3]
            return min(sum((a-b)**2 for a,b in zip(rgb,target)) for target in targets)
        seed = min(((x,y) for y in range(top,bottom) for x in range(left,right)
                    if not empty[x,y]),key=distance,default=None)
        if seed is None:
            continue
        match = nearest_colors(pixels[seed][:3],palette,top_n=1)[0]
        if match["色号"] in feature["codes"] and match["ΔE00"] <= 8:
            region["seed"] = list(seed)
            regions.append(region)
    return {"regions":regions} if regions else None


def review_features(matrix, source_size, features, palette):
    """Check observed feature regions at the actual output resolution."""
    if not isinstance(features, list) or not features:
        raise ValueError("请登记原图实际必须保留的关键细节")
    width, height = source_size
    cols, rows = len(matrix[0]), len(matrix)
    records = []
    positions = {}
    for feature in features:
        if not isinstance(feature, dict):
            raise ValueError("关键细节记录必须为对象")
        name = feature.get("name")
        box = feature.get("source_region")
        codes = feature.get("codes")
        minimum = feature.get("min_cells")
        if not isinstance(name, str) or not name.strip() or name in positions:
            raise ValueError("关键细节名称为空或重复")
        if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError("关键细节需要实际原图的像素范围")
        left, top, right, bottom = box
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError(f"{name} 的原图范围越界")
        if not isinstance(codes, list) or not codes or any(code not in palette for code in codes):
            raise ValueError(f"{name} 需要真实色板中的色号或 EMPTY")
        if type(minimum) is not int or minimum < 1:
            raise ValueError(f"{name} 需要按照实际可辨认程度声明最少格数")
        x0, x1 = left * cols // width, (right * cols + width - 1) // width
        y0, y1 = top * rows // height, (bottom * rows + height - 1) // height
        cells = {
            (y, x)
            for y in range(y0, y1) for x in range(x0, x1)
            if matrix[y][x]["code"] in codes
        }
        positions[name] = cells
        records.append({
            "name": name,
            "source_region": box,
            "projected_width_cells": round((right-left)*cols/width, 2),
            "projected_height_cells": round((bottom-top)*rows/height, 2),
            "matching_cells": len(cells), "min_cells": minimum,
            "matching_positions": [[y+1, x+1] for y, x in sorted(cells)],
            "shortfall": len(cells) < minimum,
            "separation_warnings": [],
        })
    for feature, record in zip(features, records):
        separate = feature.get("separate_from", [])
        if not isinstance(separate, list) or any(name not in positions or name == record["name"] for name in separate):
            raise ValueError("需要分开的细节必须引用其他已登记的名称")
        for name in separate:
            other = positions[name]
            cells = positions[record["name"]]
            if any(neighbor in other for y, x in cells
                   for neighbor in ((y,x),(y-1,x),(y+1,x),(y,x-1),(y,x+1))):
                record["separation_warnings"].append(name)
    return records


def check_design(image, database, lock, features, output, *, allowed_codes=None,
                 background=None, single_piece=False, stroke_policy=None):
    spec = require_board_lock(lock)
    check_canvas(image, spec)
    source_sha, database_sha = sha256_input(image), sha256_input(database)
    with open_image(image) as source:
        source_size = source.size
    palette_entries = load_palette(database)
    if allowed_codes is not None:
        palette_entries = [entry for entry in palette_entries if entry["code"] in allowed_codes]
    palette = {entry["code"] for entry in palette_entries}
    if stroke_policy is None:
        stroke_policy = select_stroke_policy(image,palette_entries,features,background)
    matrix = voted_matrix(image, database, spec["cols"], spec["rows"],
                          allowed_codes=allowed_codes, background=background, stroke_policy=stroke_policy)
    observed = review_features(matrix, source_size, features, palette | {"EMPTY"})
    mixing = source_mixing(matrix, matrix)
    geometry = review_geometry(matrix)
    layout = review_colors(matrix)
    strokes = stroke_summary(matrix)
    issues = [f"{item['name']} 留下的色格不足" for item in observed if item["shortfall"]]
    issues.extend(f"{item['name']} 与 {name} 可能黏连"
                  for item in observed for name in item["separation_warnings"])
    if strokes["conflicts"]:
        issues.append("细线之间或保护区域出现抢格，请核对具体坐标")
    if geometry["beads"] == 0:
        issues.append("试转没有实体豆格")
    if single_piece and geometry["component_count"] != 1:
        issues.append("独立拼豆作品仍有分离的实体块")
    warnings = []
    if mixing["needs_pixel_approval"]:
        warnings.append("多数实体格的选用色覆盖不足一半，请检查是否需要整理反光、细线和近色")
    if single_piece and geometry["single_bead_joins"]:
        warnings.append("存在单格连接，请查看实际连接牢固性")
    if sha256_input(image) != source_sha or sha256_input(database) != database_sha:
        raise ValueError("试转期间原图或色卡发生变化")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    native = pattern_pixels(matrix)
    enlarged = native.resize((native.width*6, native.height*6), Image.Resampling.NEAREST)
    preview = output/"internal_pixel_preview.png"
    enlarged.save(preview)
    report = {
        "brand": "初柒 CHU QI", "account": "117148516",
        "status": "needs_revision" if issues else "visual_review_required",
        "source_sha256": source_sha, "database_sha256": database_sha,
        "board_lock": spec, "matrix_sha256": matrix_fingerprint(matrix),
        "preview": preview.name, "preview_sha256": sha256_input(preview),
        "features": observed, "issues": issues, "warnings": warnings,
        "source_mixing": mixing, "beads": geometry["beads"],
        "components": geometry["component_count"], "colors": layout["colors"],
        "small_color_patches": len(layout["small_patches"]),
        "different_color_neighbors": layout["different_color_neighbors"],
        "stroke_review": strokes,
        "visual_detail_status": "not_reviewed",
    }
    if stroke_policy is not None:
        policy_file = output/"stroke_policy.json"
        policy_file.write_text(json.dumps(stroke_policy,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        report["stroke_policy"] = policy_file.name
    detail_path=write_detail_review(matrix,output/"detail_review",artwork=image)
    report["detail_review"]=detail_path.relative_to(output).as_posix()
    (output/"preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="初柒原创原图：内部试转与关键细节可辨认性检查")
    for name in ("image", "database", "board-lock", "features", "out"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--allowed-codes", nargs="+")
    parser.add_argument("--background-policy")
    parser.add_argument("--stroke-policy", help="已观察的细线和色点的原图取样与保护区域")
    parser.add_argument("--single-piece", action="store_true", help="检查单件需要相连的作品")
    args = parser.parse_args()
    try:
        lock = json.loads(Path(args.board_lock).read_text(encoding="utf-8-sig"))
        features = json.loads(Path(args.features).read_text(encoding="utf-8-sig"))
        background = json.loads(Path(args.background_policy).read_text(encoding="utf-8-sig")) if args.background_policy else None
        stroke_policy = json.loads(Path(args.stroke_policy).read_text(encoding="utf-8-sig")) if args.stroke_policy else None
        report = check_design(image_argument(args.image), args.database, lock, features, args.out,
                              allowed_codes=args.allowed_codes, background=background,
                              single_piece=args.single_piece, stroke_policy=stroke_policy)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(2 if report["issues"] else 0)


if __name__ == "__main__":
    main()
