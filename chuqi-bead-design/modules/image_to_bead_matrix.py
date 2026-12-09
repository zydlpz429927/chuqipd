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
from PIL import Image, ImageDraw, ImageFont
from mard_color_matcher import load_palette, nearest_colors

def sample_artwork(image_path, cols, rows, fit="contain"):
    """Fit the whole artwork without stretching. Sampling is not semantic retouching."""
    if cols < 1 or rows < 1:
        raise ValueError("行列数必须为正整数")
    if fit not in ("contain", "stretch"):
        raise ValueError("fit必须为contain或stretch")
    with Image.open(image_path) as source:
        im = source.convert("RGBA")
    if fit == "stretch":
        return im.resize((cols, rows), Image.Resampling.BOX)
    scale = min(cols / im.width, rows / im.height)
    width = min(cols, max(1, round(im.width * scale)))
    height = min(rows, max(1, round(im.height * scale)))
    small = im.resize((width, height), Image.Resampling.BOX)
    canvas = Image.new("RGBA", (cols, rows), (0, 0, 0, 0))
    # No alpha mask: pasting with the image as its own mask would square its alpha.
    canvas.paste(small, ((cols-width)//2, (rows-height)//2))
    return canvas

def build_matrix(image_path, database_path, cols, rows, alpha_threshold=16, fit="contain"):
    small = sample_artwork(image_path, cols, rows, fit)
    palette = load_palette(database_path)
    if not palette:
        raise ValueError("数据库没有可用颜色值；不得自行生成或猜测色号。")
    matches = {}
    matrix = []
    for y in range(rows):
        line = []
        for x in range(cols):
            r,g,b,a = small.getpixel((x,y))
            if a < alpha_threshold:
                line.append({"row":y+1,"col":x+1,"code":"EMPTY","rgb":[r,g,b,a],"delta_e00":None})
            else:
                key = (r,g,b)
                if key not in matches:
                    matches[key] = nearest_colors(key, palette, top_n=1)[0]
                match = matches[key]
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

def apply_cell_corrections(matrix, database_path, payload):
    """Apply explicitly reviewed cell edits atomically; never infer missing facial features."""
    if not isinstance(payload, dict) or not isinstance(payload.get("cells"), list) or not payload["cells"]:
        raise ValueError("需提供非空的逐格修补列表，空模板不算已修补")
    if payload.get("based_on_sha256") != matrix_fingerprint(matrix):
        raise ValueError("修补记录与基础矩阵不一致，需重新核对坐标")
    if not matrix or not matrix[0] or any(len(row) != len(matrix[0]) for row in matrix):
        raise ValueError("矩阵必须为非空矩形")
    palette = {p["code"]: p for p in load_palette(database_path)}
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

def export(matrix, outdir, stem="chuqi_pattern"):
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
        "color_data_status":"DOCX附件数字底色匹配，非实物色卡校准"
    }
    json_path.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    return flat_path, json_path, counts

def render_pattern_preview(matrix, outdir, stem="chuqi_pattern", scale=8):
    """Internal nearest-neighbor preview: no text or grid can hide the actual pixels."""
    if type(scale) is not int or scale < 1:
        raise ValueError("预览缩放必须为正整数")
    rows, cols = len(matrix), len(matrix[0])
    im = Image.new("RGBA", (cols, rows), (0, 0, 0, 0))
    for y, row in enumerate(matrix):
        for x, cell in enumerate(row):
            if cell["code"] != "EMPTY":
                hx = cell["matched_hex"].lstrip("#")
                im.putpixel((x, y), tuple(int(hx[i:i+2], 16) for i in (0, 2, 4)) + (255,))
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
    ap.add_argument("--image",required=True)
    ap.add_argument("--database",required=True)
    ap.add_argument("--cols",type=int,required=True)
    ap.add_argument("--rows",type=int,required=True)
    ap.add_argument("--out",default="output")
    ap.add_argument("--stem",default="chuqi_pattern")
    ap.add_argument("--fit",choices=("contain","stretch"),default="contain",help="默认等比居中留空；stretch仅用于明确允许拉伸的兼容任务")
    ap.add_argument("--corrections",help="可选的人工逐格修补JSON；需基础矩阵指纹、坐标及原色号")
    args=ap.parse_args()
    if args.cols<1 or args.rows<1:
        ap.error("行列数必须为正整数")
    matrix=build_matrix(args.image,args.database,args.cols,args.rows,fit=args.fit)
    if args.corrections:
        try:
            payload=json.loads(Path(args.corrections).read_text(encoding="utf-8"))
            matrix=apply_cell_corrections(matrix,args.database,payload)
        except (ValueError, KeyError, TypeError) as exc:
            ap.error(str(exc))
    csvp,jsonp,counts=export(matrix,args.out,args.stem)
    png=render_preview(matrix,counts,args.out,args.stem)
    pattern=render_pattern_preview(matrix,args.out,args.stem)
    print(json.dumps({"csv":str(csvp),"json":str(jsonp),"preview":str(png),
                      "pattern_preview":str(pattern),
                      "rows":args.rows,"cols":args.cols,"counts":counts,
                      "fit":args.fit,"matrix_sha256":matrix_fingerprint(matrix),
                      "visual_detail_status":"not_reviewed","delivery_status":"technical_preview_only"},
                     ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
