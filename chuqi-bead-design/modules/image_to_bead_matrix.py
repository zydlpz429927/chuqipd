#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
初柒程序化像素化与矩阵生成 MVP
输入：已由用户确认并锁定的视觉稿 + MARD JSON数据库
输出：逐格CSV、JSON、色号统计、矩阵预览PNG
注意：当前色卡颜色是DOCX附件数字底色，不是实物校准值。
"""
from __future__ import annotations
import argparse, csv, json, math
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from mard_color_matcher import load_palette, nearest_colors

def build_matrix(image_path, database_path, cols, rows, alpha_threshold=16):
    im = Image.open(image_path).convert("RGBA")
    # BOX reduces aliasing while retaining a deterministic grid sampling basis.
    small = im.resize((cols, rows), Image.Resampling.BOX)
    palette = load_palette(database_path)
    matrix = []
    for y in range(rows):
        line = []
        for x in range(cols):
            r,g,b,a = small.getpixel((x,y))
            if a < alpha_threshold:
                line.append({"row":y+1,"col":x+1,"code":"EMPTY","rgb":[r,g,b,a],"delta_e00":None})
            else:
                match = nearest_colors((r,g,b), palette, top_n=1)[0]
                line.append({
                    "row":y+1, "col":x+1, "code":match["色号"],
                    "rgb":[r,g,b,a], "matched_hex":match["HEX"],
                    "delta_e00":match["ΔE00"],
                    "validation":match["验证状态"]
                })
        matrix.append(line)
    return matrix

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
        "color_counts":counts,
        "non_empty_beads":sum(counts.values()),
        "empty_cells":rows*cols-sum(counts.values()),
        "color_data_status":"DOCX附件数字底色匹配，非实物色卡校准"
    }
    json_path.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    return flat_path, json_path, counts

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
    args=ap.parse_args()
    if args.cols<1 or args.rows<1:
        ap.error("行列数必须为正整数")
    matrix=build_matrix(args.image,args.database,args.cols,args.rows)
    csvp,jsonp,counts=export(matrix,args.out,args.stem)
    png=render_preview(matrix,counts,args.out,args.stem)
    print(json.dumps({"csv":str(csvp),"json":str(jsonp),"preview":str(png),
                      "rows":args.rows,"cols":args.cols,"counts":counts},
                     ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
