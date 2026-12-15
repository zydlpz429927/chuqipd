"""组成同色板预览：所有成员以同一豆格单位并排，保留透明区域和实际颜色。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

from image_to_bead_matrix import build_matrix, matrix_fingerprint, pattern_pixels
from mard_color_matcher import load_palette
from verify_delivery import sha


def write_previews(spec_path, database, destination, font_path):
    spec_path = Path(spec_path)
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    parts = spec["parts"]
    codes = spec["allowed_codes"]
    gap = spec.get("gap", 2)
    columns = spec.get("columns", len(parts))
    scale = spec.get("display_scale", 6)
    if len(parts) < 2:
        raise ValueError("合图需要至少两款像素原图")
    if type(gap) is not int or gap < 0 or type(columns) is not int or not 1 <= columns <= len(parts):
        raise ValueError("间距和列数必须为有效的整数格")
    if type(scale) is not int or scale < 1:
        raise ValueError("展示比例必须为正整数")
    if not isinstance(codes, list) or not codes or len(set(codes)) != len(codes):
        raise ValueError("需要一份明确且无重复的系列色板")
    database_hash = sha(database)
    palette = {entry["code"]: entry for entry in load_palette(database)}
    if set(codes) - palette.keys():
        raise ValueError("系列色板含不存在或待核对的色号")
    if len({palette[code]["rgb"] for code in codes}) != len(codes):
        raise ValueError("系列色板存在同RGB异号，请在定稿前指定唯一色号")

    rendered = []
    for item in parts:
        source = spec_path.parent / item["source"]
        cols, rows = item["cols"], item["rows"]
        if type(cols) is not int or type(rows) is not int or min(cols, rows) < 1:
            raise ValueError("每款行列数必须是正整数")
        source_hash = sha(source)
        matrix = build_matrix(source, database, cols, rows, sampling="locked", allowed_codes=codes)
        if sha(source) != source_hash:
            raise ValueError("转换期间原图发生变化，请重新预览")
        rendered.append((item["name"], pattern_pixels(matrix), matrix_fingerprint(matrix), source_hash))
    if sha(database) != database_hash:
        raise ValueError("制作期间色板发生变化，请重新预览")

    tile_w = max(picture.width for _, picture, _, _ in rendered)
    tile_h = max(picture.height for _, picture, _, _ in rendered)
    bands = (len(parts) + columns - 1) // columns
    combined = Image.new("RGBA", (columns*tile_w+(columns-1)*gap, bands*tile_h+(bands-1)*gap))
    records = []
    for index, (name, picture, digest, source_hash) in enumerate(rendered):
        band, column = divmod(index, columns)
        x = column*(tile_w+gap)+(tile_w-picture.width)//2
        y = band*(tile_h+gap)+(tile_h-picture.height)//2
        combined.paste(picture, (x,y))
        records.append({"name":name,"file":f"初柒_{index+1:02d}_纯净图.png","x":x,"y":y,
                        "cols":picture.width,"rows":picture.height,
                        "matrix_sha256":digest,"source_sha256":source_hash})

    destination = Path(destination)
    if destination.exists():
        raise FileExistsError("输出目录已存在，请为此次预览指定新目录")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Build the whole set before exposing the directory to callers.
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "preview"
        stage.mkdir()
        for record, (_, picture, _, _) in zip(records, rendered):
            picture.save(stage / record["file"])
        combined.save(stage / "初柒_系列_透明合图.png")
        artwork = combined.resize((combined.width*scale,combined.height*scale), Image.Resampling.NEAREST)
        title = ImageFont.truetype(str(font_path), 28)
        regular = ImageFont.truetype(str(font_path), 17)
        width = max(640, artwork.width+64)
        swatches_per_row = max(1,(width-64)//128)
        swatch_bands = (len(codes)+swatches_per_row-1)//swatches_per_row
        view = Image.new("RGB",(width, artwork.height+180+42*swatch_bands),"#FFF9F0")
        pen = ImageDraw.Draw(view)
        pen.text((32,24),"初柒 CHU QI · 同色板合图预览",font=title,fill="#44262D")
        pen.text((32,63),"账号 117148516 · 颜色按 MARD 附件参考值",font=regular,fill="#5C474A")
        pen.rectangle((32,104,width-32,artwork.height+124),fill="white")
        view.paste(artwork,((width-artwork.width)//2,114),artwork)
        for index, code in enumerate(codes):
            line, column = divmod(index,swatches_per_row)
            x, y = 32+column*128, artwork.height+144+line*42
            pen.rectangle((x,y,x+22,y+22),fill=palette[code]["rgb"],outline="#AA9190")
            pen.text((x+32,y),code,font=regular,fill="#44262D")
        view.save(stage / "初柒_系列_同色板预览.png")
        payload = {"brand":"初柒 CHU QI","account":"117148516","status":"composition_preview",
                   "database_sha256":database_hash,"shared_palette":{code:palette[code]["hex"] for code in codes},
                   "canvas":{"cols":combined.width,"rows":combined.height},"parts":records}
        (stage / "合图记录.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        destination.mkdir()
        copied = []
        try:
            for file in sorted(stage.iterdir()):
                target = destination / file.name
                copied.append(target)
                copyfile(file,target)
        except OSError:
            for target in copied:
                target.unlink(missing_ok=True)
            destination.rmdir()
            raise
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("spec", "database", "out", "font"):
        parser.add_argument("--"+arg, required=True)
    args = parser.parse_args()
    try:
        records = write_previews(args.spec,args.database,args.out,args.font)
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(records,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
