#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
初柒程序化像素化与矩阵生成 MVP
输入：已由用户确认并锁定的视觉稿 + MARD JSON数据库
输出：逐格CSV、JSON、色号统计、矩阵预览PNG
注意：当前色卡颜色是DOCX附件数字底色，不是实物校准值。
"""
from __future__ import annotations
import argparse, csv, json, math, hashlib, copy
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw
from board_spec import check_canvas, require_board_lock
from image_input import image_argument, open_image, require_visible_reference, sha256_input
from mard_color_matcher import load_palette, nearest_colors

PIPELINE_VERSION = "6.5"

def sample_artwork(image_path, cols, rows, fit="contain", sampling="box"):
    """Fit the whole artwork without stretching. Sampling is not semantic retouching."""
    if cols < 1 or rows < 1:
        raise ValueError("行列数必须为正整数")
    if fit not in ("contain", "stretch"):
        raise ValueError("fit必须为contain或stretch")
    with open_image(image_path) as source:
        im = source.convert("RGBA")
    if sampling in ("exact", "locked"):
        # Only a real, uniformly scaled pixel master can be read one cell at a time.
        if im.width % cols or im.height % rows or im.width // cols != im.height // rows:
            raise ValueError("exact要求原生像素母版或等倍整数放大图，不能将普通插画声称为逐格无损")
        factor = im.width // cols
        result = Image.new("RGBA", (cols, rows))
        for y in range(rows):
            for x in range(cols):
                tile = im.crop((x*factor,y*factor,(x+1)*factor,(y+1)*factor))
                colors = tile.getcolors(maxcolors=1)
                if colors is None:
                    raise ValueError(f"exact母版第{y+1}行第{x+1}列含多种RGBA，不能无损读取")
                result.putpixel((x,y), colors[0][1])
        return result
    if sampling not in ("box", "nearest"):
        raise ValueError("sampling必须为box、nearest或exact")
    resampler = Image.Resampling.BOX if sampling == "box" else Image.Resampling.NEAREST
    if fit == "stretch":
        return im.resize((cols, rows), resampler)
    scale = min(cols / im.width, rows / im.height)
    width = min(cols, max(1, round(im.width * scale)))
    height = min(rows, max(1, round(im.height * scale)))
    small = im.resize((width, height), resampler)
    canvas = Image.new("RGBA", (cols, rows), (0, 0, 0, 0))
    # No alpha mask: pasting with the image as its own mask would square its alpha.
    canvas.paste(small, ((cols-width)//2, (rows-height)//2))
    return canvas

def build_matrix(image_path, database_path, cols, rows, alpha_threshold=16, fit="contain", sampling="box", allowed_codes=None, max_delta_e00=None, background=None, quantization_colors=128, uniform_regions=None, stroke_policy=None):
    if type(alpha_threshold) is not int or not 1 <= alpha_threshold <= 255:
        raise ValueError("alpha_threshold必须为1到255的整数")
    if max_delta_e00 is not None and (not math.isfinite(max_delta_e00) or max_delta_e00 < 0):
        raise ValueError("最大色差必须为非负有限数")
    if sampling=="palette_vote":
        if max_delta_e00 is not None:
            raise ValueError("palette_vote是源色分区投票，不提供单格自动色差保证；请实际审阅色板")
        from source_grounded import voted_matrix
        return voted_matrix(image_path,database_path,cols,rows,fit=fit,allowed_codes=allowed_codes,background=background,quantization_colors=quantization_colors,uniform_regions=uniform_regions,stroke_policy=stroke_policy)
    if uniform_regions is not None or stroke_policy is not None:
        raise ValueError("统一用色规则仅用于 palette_vote，锁定稿的颜色直接从母版读取")
    if sampling == "locked" and (not allowed_codes or fit != "contain" or background is not None or max_delta_e00 is not None):
        raise ValueError("locked要求明确的真实色号清单，不允许拉伸、去底或色差替换")
    small = sample_artwork(image_path, cols, rows, fit, sampling)
    palette = load_palette(database_path)
    if allowed_codes is not None:
        available = {p["code"] for p in palette}
        requested = set(allowed_codes)
        if not requested or requested - available:
            raise ValueError("指定色板含无可用色值的色号（如待核对H1），或色板为空")
        palette = [p for p in palette if p["code"] in requested]
    if not palette:
        raise ValueError("数据库没有可用颜色值；不得自行生成或猜测色号。")
    exact_colors = {}
    if sampling == "locked":
        for item in palette:
            exact_colors.setdefault(item["rgb"], []).append(item)
    matches = {}
    matrix = []
    for y in range(rows):
        line = []
        for x in range(cols):
            r,g,b,a = small.getpixel((x,y))
            if sampling == "locked" and a not in (0, 255):
                raise ValueError(f"第{y+1}行第{x+1}列含半透明，需在锁定原稿前确定实体豆或留空")
            if a < alpha_threshold:
                line.append({"row":y+1,"col":x+1,"code":"EMPTY","rgb":[r,g,b,a],"delta_e00":None})
            else:
                key = (r,g,b)
                if key not in matches:
                    if sampling == "locked":
                        options = exact_colors.get(key, [])
                        if len(options) != 1:
                            problem = "锁定色板没有该RGB" if not options else "该RGB对应多个锁定色号"
                            raise ValueError(f"第{y+1}行第{x+1}列{problem}，请明确原稿用色，不可代换或猜编号")
                        chosen = options[0]
                        matches[key] = {"色号": chosen["code"], "HEX": chosen["hex"], "ΔE00": 0, "验证状态": chosen["validation"]}
                    else:
                        matches[key] = nearest_colors(key, palette, top_n=1)[0]
                match = matches[key]
                if max_delta_e00 is not None and match["ΔE00"] > max_delta_e00:
                    raise ValueError(f"第{y+1}行第{x+1}列色差超限，需要调整真实色板或人工确认")
                line.append({
                    "row":y+1, "col":x+1, "code":match["色号"],
                    "rgb":[r,g,b,a], "matched_hex":match["HEX"],
                    "delta_e00":match["ΔE00"],
                    "validation":match["验证状态"]
                })
        matrix.append(line)
    return matrix

def matrix_fingerprint(matrix):
    """Bind manual pixel corrections to their exact base codes/colors and dimensions."""
    content = [[(c["code"], c.get("matched_hex")) for c in row] for row in matrix]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()

def apply_cell_corrections(matrix, database_path, payload, allowed_codes=None):
    """Apply explicitly reviewed cell edits atomically; never infer missing facial features."""
    if not isinstance(payload, dict) or not isinstance(payload.get("cells"), list) or not payload["cells"]:
        raise ValueError("需提供非空的逐格修补列表，空模板不算已修补")
    if payload.get("based_on_sha256") != matrix_fingerprint(matrix):
        raise ValueError("修补记录与基础矩阵不一致，需重新核对坐标")
    if not matrix or not matrix[0] or any(len(row) != len(matrix[0]) for row in matrix):
        raise ValueError("矩阵必须为非空矩形")
    palette = {p["code"]: p for p in load_palette(database_path)}
    if allowed_codes is not None:
        requested = set(allowed_codes)
        if not requested or requested-set(palette):
            raise ValueError("修补可用色板为空或含待核对/不存在的色号")
        palette = {code:value for code,value in palette.items() if code in requested}
    result = copy.deepcopy(matrix)
    seen = set()
    for edit in payload["cells"]:
        if not isinstance(edit, dict):
            raise ValueError("每格修补必须为含坐标和色号的记录")
        row, col = edit.get("row"), edit.get("col")
        if type(row) is not int or type(col) is not int or not (1 <= row <= len(matrix) and 1 <= col <= len(matrix[0])):
            raise ValueError("修补坐标必须是矩阵内从1开始的整数")
        if (row, col) in seen:
            raise ValueError("同一格不可重复修补")
        seen.add((row, col))
        old = matrix[row-1][col-1]
        if edit.get("expected_code") != old["code"]:
            raise ValueError("修补前色号不一致，需重新核对")
        code = edit.get("code")
        if code != "EMPTY" and code not in palette:
            raise ValueError("修补色号无可用数据库色值；H1待核对，不可编造")
        if code == old["code"]:
            raise ValueError("修补未改变色号")
        if not all(isinstance(edit.get(k), str) and edit[k].strip() for k in ("feature", "reason")):
            raise ValueError("每格修补需说明对应特征与理由")
        cell = result[row-1][col-1]
        cell.update(code=code, delta_e00=None)
        if code == "EMPTY":
            cell.pop("matched_hex", None)
            cell.pop("validation", None)
        else:
            cell.update(matched_hex=palette[code]["hex"], validation=palette[code]["validation"])
        cell["manual_edit"] = {"previous_code":old["code"], "feature":edit["feature"], "reason":edit["reason"], "basis":"人工逐格修补，非自动细节识别"}
    return result

def summarize(matrix):
    counts = Counter()
    for row in matrix:
        for cell in row:
            if cell["code"] != "EMPTY":
                counts[cell["code"]] += 1
    return dict(sorted(counts.items()))

def export(matrix, outdir, stem="chuqi_pattern", provenance=None):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    rows, cols = len(matrix), len(matrix[0]) if matrix else 0
    flat_path = outdir / f"{stem}_matrix.csv"
    with flat_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["row","col","code","source_rgba","matched_hex","delta_e00","validation"])
        for row in matrix:
            for c in row:
                w.writerow([c["row"],c["col"],c["code"],json.dumps(c.get("rgb",[])),
                            c.get("matched_hex",""),c.get("delta_e00",""),c.get("validation","")])
    json_path = outdir / f"{stem}_matrix.json"
    counts = summarize(matrix)
    payload = {
        "brand":"初柒 CHU QI", "account":"117148516",
        "rows":rows, "cols":cols, "matrix":matrix,
        "matrix_sha256":matrix_fingerprint(matrix),
        "color_counts":counts,
        "non_empty_beads":sum(counts.values()),
        "empty_cells":rows*cols-sum(counts.values()),
        "visual_detail_status":"not_reviewed",
        "manual_correction_cells":sum("manual_edit" in c for row in matrix for c in row),
        "provenance":provenance or {},
        "color_data_status":"DOCX附件数字底色匹配，非实物色卡校准"
    }
    json_path.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    return flat_path, json_path, counts

def pattern_pixels(matrix):
    """Native one-pixel-per-bead image shared by pure exports and compositions."""
    rows, cols = len(matrix), len(matrix[0])
    im = Image.new("RGBA", (cols, rows), (0, 0, 0, 0))
    for y, row in enumerate(matrix):
        for x, cell in enumerate(row):
            if cell["code"] != "EMPTY":
                hx = cell["matched_hex"].lstrip("#")
                im.putpixel((x, y), tuple(int(hx[i:i+2], 16) for i in (0, 2, 4)) + (255,))
    return im


def render_pattern_preview(matrix, outdir, stem="chuqi_pattern", scale=8):
    """Internal nearest-neighbor preview: no text or grid can hide the actual pixels."""
    if type(scale) is not int or scale < 1:
        raise ValueError("预览缩放必须为正整数")
    im = pattern_pixels(matrix)
    cols, rows = im.size
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"{stem}_pattern_preview.png"
    im.resize((cols*scale, rows*scale), Image.Resampling.NEAREST).save(path)
    return path

def render_preview(matrix, counts, outdir, stem="chuqi_pattern", cell=16):
    outdir = Path(outdir)
    rows, cols = len(matrix), len(matrix[0])
    margin = 42
    width, height = margin*2 + cols*cell, margin*2 + rows*cell
    im = Image.new("RGB",(width,height),(250,250,250))
    d = ImageDraw.Draw(im)
    # Map matched HEX from each matrix cell; EMPTY stays transparent-style light gray.
    for y,row in enumerate(matrix):
        for x,c in enumerate(row):
            if c["code"] == "EMPTY":
                color = (238,238,238)
            else:
                hx = c["matched_hex"].lstrip("#")
                color = tuple(int(hx[i:i+2],16) for i in (0,2,4))
            x0,y0 = margin+x*cell, margin+y*cell
            d.rectangle((x0,y0,x0+cell-1,y0+cell-1),fill=color,outline=(190,190,190))
    # 10-cell major guide lines
    for x in range(0,cols+1,10):
        xx=margin+x*cell
        d.line((xx,margin,xx,margin+rows*cell),fill=(65,65,65),width=2)
    for y in range(0,rows+1,10):
        yy=margin+y*cell
        d.line((margin,yy,margin+cols*cell,yy),fill=(65,65,65),width=2)
    # coordinate ticks
    for x in range(cols):
        if x%5==0:
            d.text((margin+x*cell,margin-17),str(x+1),fill=(30,30,30))
    for y in range(rows):
        if y%5==0:
            d.text((4,margin+y*cell),str(y+1),fill=(30,30,30))
    p=outdir/f"{stem}_grid_preview.png"
    im.save(p)
    return p

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--image",required=True,help="本地图片路径，或用 - 读取输入流中的原始附件图片")
    ap.add_argument("--database",required=True)
    ap.add_argument("--cols",type=int)
    ap.add_argument("--rows",type=int)
    ap.add_argument("--board-lock",help="已确认的钉板规格JSON；行列可直接沿用锁定值")
    ap.add_argument("--approved-artwork",help="用锁定像素母版施工时提供实际已确认的插画原图")
    ap.add_argument("--visible-reference",help="只能看到原图时，已确认聊天原图的记录JSON（使用锁定像素母版）")
    ap.add_argument("--out",default="output")
    ap.add_argument("--stem",default="chuqi_pattern")
    ap.add_argument("--fit",choices=("contain","stretch"),default="contain",help="默认等比居中留空；stretch仅用于明确允许拉伸的兼容任务")
    ap.add_argument("--sampling",choices=("box","nearest","exact","palette_vote","locked"),default="box",help="一比一施工使用locked；其他模式可制作像素候选")
    ap.add_argument("--background-policy",help="palette_vote的显式背景策略JSON；默认只按alpha留空，不自动擦除白豆")
    ap.add_argument("--quantization-colors",type=int,default=128,help="palette_vote内部源色分区数，不是最终色号数")
    ap.add_argument("--feature-policy",help="palette_vote可选已观察细节JSON列表；只投影有真实源色支持的细线")
    ap.add_argument("--uniform-policy",help="已核对平涂和描边的近色归并区域 JSON，用于 palette_vote")
    ap.add_argument("--stroke-policy",help="已观察的极细线条和色点的原图取样与保护区域 JSON")
    ap.add_argument("--construction-font",help="可选实际中文字体文件；同一入口导出并检查逐格编号施工候选")
    ap.add_argument("--title",default="拼豆图纸复核候选")
    ap.add_argument("--allowed-codes",nargs="+",help="仅使用列出的本包真实色号；不含待核对H1")
    ap.add_argument("--max-delta-e00",type=float,help="可选色差阈值，超限停止；不是细节或实物色彩保证")
    ap.add_argument("--corrections",help="可选的人工逐格修补JSON；需基础矩阵指纹、坐标及原色号")
    args=ap.parse_args()
    try:
        if args.image == "-" and args.approved_artwork == "-":
            raise ValueError("单个输入流只能传一张图片，另一张使用程序已有的临时文件或路径")
        if args.visible_reference and (not args.board_lock or args.sampling != "locked" or args.approved_artwork):
            raise ValueError("可见原图路径需要规格锁定和locked像素母版，且不同时声明原图文件")
        visible_reference = None
        if args.visible_reference:
            visible_reference = require_visible_reference(
                json.loads(Path(args.visible_reference).read_text(encoding="utf-8-sig")))
        source = image_argument(args.image)
        source_sha, database_sha = sha256_input(source), sha256_input(args.database)
        board_lock = None
        artwork = None
        if args.board_lock:
            board_lock = require_board_lock(
                json.loads(Path(args.board_lock).read_text(encoding="utf-8-sig")), args.cols, args.rows)
            args.cols, args.rows = board_lock["cols"], board_lock["rows"]
            if args.fit != "contain":
                raise ValueError("锁定规格后禁止拉伸")
            if args.sampling == "locked":
                if args.approved_artwork:
                    artwork = image_argument(args.approved_artwork)
                elif visible_reference is None:
                    raise ValueError("锁定像素母版前须提供已确认的插画原图")
            else:
                artwork = source
            if artwork is not None:
                artwork_sha = sha256_input(artwork)
                check_canvas(artwork, board_lock)
        if args.approved_artwork and (board_lock is None or args.sampling != "locked"):
            raise ValueError("--approved-artwork 用于带规格锁定的像素母版施工")
        if args.cols is None or args.rows is None or min(args.cols, args.rows) < 1:
            raise ValueError("请提供正整数行列数或已确认的规格")
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    if args.background_policy and args.sampling!='palette_vote':ap.error('背景策略仅用于palette_vote，其他候选不能静默忽略背景设置')
    if args.uniform_policy and args.sampling != "palette_vote":
        ap.error("统一用色规则仅用于 palette_vote")
    if args.stroke_policy and args.sampling != "palette_vote":
        ap.error("细线投影仅用于 palette_vote")
    try:
        background=json.loads(Path(args.background_policy).read_text(encoding="utf-8")) if args.background_policy else None
        uniform_regions=json.loads(Path(args.uniform_policy).read_text(encoding="utf-8")) if args.uniform_policy else None
        if args.uniform_policy and not isinstance(uniform_regions, dict):
            raise ValueError("统一用色规则必须为 JSON 对象")
        stroke_policy=json.loads(Path(args.stroke_policy).read_text(encoding="utf-8-sig")) if args.stroke_policy else None
        matrix=build_matrix(source,args.database,args.cols,args.rows,fit=args.fit,sampling=args.sampling,allowed_codes=args.allowed_codes,max_delta_e00=args.max_delta_e00,background=background,quantization_colors=args.quantization_colors,uniform_regions=uniform_regions,stroke_policy=stroke_policy)
    except (ValueError,OSError) as exc:ap.error(str(exc))
    baseline = matrix
    if args.corrections:
        if args.sampling in ("exact","locked"):
            ap.error("逐格保留模式不能改格。先修订原图并重新锁定")
        try:
            payload=json.loads(Path(args.corrections).read_text(encoding="utf-8"))
            matrix=apply_cell_corrections(matrix,args.database,payload,allowed_codes=args.allowed_codes)
        except (ValueError, KeyError, TypeError) as exc:
            ap.error(str(exc))
    features=[]
    if args.feature_policy:
        if args.sampling!='palette_vote':ap.error('细节源色投影只用于palette_vote候选')
        from source_grounded import preserve_source_feature
        try:
            features=json.loads(Path(args.feature_policy).read_text(encoding='utf-8'))
            if not isinstance(features,list):raise ValueError('细节策略必须为已观察细节的列表')
            with open_image(source) as original:source_size=original.size
            for feature in features:
                if args.allowed_codes and any(c!='EMPTY' and c not in args.allowed_codes for c in feature.get('codes',[])):
                    raise ValueError('细节投影不可超出锁定色板')
                matrix=preserve_source_feature(matrix,args.database,source_size,feature,fit=args.fit)
        except (ValueError,KeyError,TypeError) as exc:ap.error(str(exc))
    if uniform_regions is not None or stroke_policy is not None:
        from source_grounded import uniform_conflicts
        conflicts = uniform_conflicts(matrix, baseline)
        if conflicts:
            ap.error(f"平涂或描边混入其他色号，请核对这些格子：{conflicts[:3]}")
    try:
        if (sha256_input(source) != source_sha or sha256_input(args.database) != database_sha
                or (artwork is not None and sha256_input(artwork) != artwork_sha)):
            ap.error("转换期间原图或数据库发生变化，停止导出")
    except OSError as exc:
        ap.error(str(exc))
    provenance={"source_sha256":source_sha,"database_sha256":database_sha,"fit":args.fit,"sampling":args.sampling,"allowed_codes":args.allowed_codes,"max_delta_e00":args.max_delta_e00,"background":background,"quantization_colors":args.quantization_colors,"source_features":features,"pipeline_version":PIPELINE_VERSION,"producer_sha256":sha256_input(__file__)}
    if board_lock is not None:
        provenance.update(board_lock=board_lock, approved_artwork_sha256=artwork_sha if artwork is not None else None)
    if visible_reference is not None:
        provenance["visible_reference"] = visible_reference
    if uniform_regions is not None:
        provenance["uniform_regions"] = uniform_regions
    stroke_review = None
    if stroke_policy is not None:
        from stroke_projection import stroke_summary
        provenance["stroke_policy"] = stroke_policy
        stroke_review = stroke_summary(matrix)
    mixing = None
    if args.sampling == "palette_vote":
        from source_grounded import source_mixing
        mixing = source_mixing(matrix, baseline)
    csvp,jsonp,counts=export(matrix,args.out,args.stem,provenance=provenance)
    png=render_preview(matrix,counts,args.out,args.stem)
    pattern=render_pattern_preview(matrix,args.out,args.stem)
    pure=None
    if args.sampling == "locked":
        pure=Path(args.out)/f'{args.stem}_初柒_豆好拼纯净图.png'
        pattern_pixels(matrix).save(pure)
    construction=None
    needs_pixel_approval = mixing is not None and mixing['needs_pixel_approval']
    stroke_conflicts = bool(stroke_review and stroke_review["conflicts"])
    if args.construction_font and not needs_pixel_approval and not stroke_conflicts:
        from render_construction import render_construction,verify_construction
        construction_path=Path(args.out)/f'{args.stem}_construction_candidate.png'
        status_label = "视觉复核候选" if visible_reference else (
            "锁定原图" if args.sampling == "locked" else "复核候选")
        geometry=render_construction(matrix,construction_path,args.construction_font,args.stem,args.title,status_label=status_label)
        check=verify_construction(matrix,construction_path,geometry,args.construction_font)
        construction={'path':str(construction_path),'geometry':geometry,'check':check}
    print(json.dumps({"csv":str(csvp),"json":str(jsonp),"preview":str(png),
                      "pattern_preview":str(pattern),
                      "construction":construction,"source_mixing":mixing,"stroke_review":stroke_review,"pipeline_version":PIPELINE_VERSION,"pure_pattern":str(pure) if pure else None,
                      "rows":args.rows,"cols":args.cols,"counts":counts,
                      "fit":args.fit,"matrix_sha256":matrix_fingerprint(matrix),
                      "source_access":"visible_only" if visible_reference is not None else "image_bytes",
                      "visual_detail_status":"not_reviewed","delivery_status":"needs_stroke_review" if stroke_conflicts else ("needs_pixel_approval" if needs_pixel_approval else "technical_preview_only")},
                     ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
