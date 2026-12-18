"""Author and revise an exact bead pixel canvas, without re-sampling a rendered proof."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from board_spec import check_canvas, require_board_lock
from image_input import image_argument, require_visible_reference, sha256_input
from image_to_bead_matrix import (
    PIPELINE_VERSION, apply_cell_corrections, build_matrix, export, matrix_fingerprint,
    pattern_pixels, render_pattern_preview, summarize,
)
from mard_color_matcher import load_palette
from prepare_construction import load_matrix
from render_pixel_art import render_grid_art
from review_detail_regions import write_detail_review


def code_rows(rows):
    if not isinstance(rows,list) or not rows:
        raise ValueError("请提供实际逐行像素色号")
    normalized=[]
    for row in rows:
        cells=row.split() if isinstance(row,str) else row
        if not isinstance(cells,list) or not cells or any(not isinstance(code,str) for code in cells):
            raise ValueError("每行应为真实色号列表或用空格分隔的真实色号")
        normalized.append(["EMPTY" if c=="." else c for c in cells])
    if any(len(row)!=len(normalized[0]) for row in normalized):
        raise ValueError("各行色格数必须一致")
    return normalized


def draft_matrix(cells,database):
    palette={color["code"]:color for color in load_palette(database)}
    matrix=[]
    for y,row in enumerate(code_rows(cells),1):
        line=[]
        for x,code in enumerate(row,1):
            entry={"row":y,"col":x,"code":code,"delta_e00":None}
            if code!="EMPTY":
                if code not in palette:
                    raise ValueError(f"第{y}行第{x}列色号无真实色值：{code}")
                entry.update(matched_hex=palette[code]["hex"],validation=palette[code]["validation"])
            line.append(entry)
        matrix.append(line)
    return matrix


def replace_regions(matrix,database,patches,allowed_codes=None):
    if not isinstance(patches,dict) or patches.get("based_on_sha256")!=matrix_fingerprint(matrix):
        raise ValueError("像素修补版本不符")
    edits,seen=[],set()
    for region in patches["regions"]:
        expected=code_rows(region["expected"])
        revised=code_rows(region["cells"])
        if (len(expected),len(expected[0]))!=(len(revised),len(revised[0])):
            raise ValueError("局部修补前后须保持相同形状和格数")
        top,left=region["row"],region["col"]
        if any(type(v) is not int or v<1 for v in (top,left)) or top+len(revised)-1>len(matrix) or left+len(revised[0])-1>len(matrix[0]):
            raise ValueError("局部修补超出已经锁定的像素画布")
        for y,row in enumerate(revised):
            for x,code in enumerate(row):
                r,c=top+y,left+x
                if (r,c) in seen or matrix[r-1][c-1]["code"]!=expected[y][x]:
                    raise ValueError("局部修补重叠或与原色格不一致")
                seen.add((r,c))
                if code!=expected[y][x]:
                    edits.append({"row":r,"col":c,"code":code,"expected_code":expected[y][x],
                                  "feature":region["name"],"reason":region["reason"]})
    return apply_cell_corrections(matrix,database,{"based_on_sha256":patches["based_on_sha256"],"cells":edits},allowed_codes=allowed_codes)


def write_native_art(matrix,database,lock,out,*,artwork=None,visible_reference=None,font_path=None,title=None,
                     allowed_codes=None):
    spec=require_board_lock(lock,len(matrix[0]),len(matrix))
    if (artwork is None)==(visible_reference is None):
        raise ValueError("请提供实际插画原图或已确认的可见聊天原图记录")
    if artwork is not None:
        check_canvas(artwork,spec)
    else:
        require_visible_reference(visible_reference)
    counts=summarize(matrix)
    if not counts:
        raise ValueError("像素稿没有实体豆格")
    if allowed_codes is not None and set(counts)-set(allowed_codes):
        raise ValueError("原生像素稿含用户锁定色板之外的色号")
    codes=sorted(counts)
    # Export only after checking the native raster can reproduce every real color code.
    from io import BytesIO
    buffer=BytesIO()
    pattern_pixels(matrix).save(buffer,format="PNG")
    raw=buffer.getvalue()
    locked=build_matrix(raw,database,spec["cols"],spec["rows"],sampling="locked",allowed_codes=codes)
    if matrix_fingerprint(locked)!=matrix_fingerprint(matrix):
        raise ValueError("原生像素图颜色或坐标不一致")
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    native=out/"native_pixel_master.png"
    native.write_bytes(raw)
    provenance={"sampling":"locked","fit":"contain","pipeline_version":PIPELINE_VERSION,
                "source_sha256":sha256_input(raw),"database_sha256":sha256_input(database),
                "approved_artwork_sha256":sha256_input(artwork) if artwork is not None else None,
                "allowed_codes":codes,"board_lock":spec,"native_pixel_authored":True}
    if visible_reference is not None:
        provenance["visible_reference"]=visible_reference
    csv_path,matrix_path,_=export(locked,out,"native",provenance=provenance)
    view=render_grid_art(locked,counts,out/"native_grid_preview.png",font_path=font_path,title=title)
    plain=render_pattern_preview(locked,out,"native")
    report=write_detail_review(locked,out/"detail_review",artwork=artwork,visible_reference=visible_reference)
    return {"native":str(native),"matrix":str(matrix_path),"csv":str(csv_path),
            "grid_preview":view,"plain_preview":str(plain),"detail_review":str(report),
            "matrix_sha256":matrix_fingerprint(locked),"status":"visual_review_required"}


def main():
    parser=argparse.ArgumentParser(description="初柒原生像素画：直接写入真实色号、局部整格修整")
    for name in ("database","board-lock","out"):
        parser.add_argument(f"--{name}",required=True)
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--draft")
    choice.add_argument("--base")
    parser.add_argument("--patches")
    parser.add_argument("--allowed-codes",nargs="+")
    parser.add_argument("--artwork")
    parser.add_argument("--visible-reference")
    parser.add_argument("--font")
    parser.add_argument("--title")
    args=parser.parse_args()
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    try:
        lock=require_board_lock(read(args.board_lock))
        allowed=args.allowed_codes
        if args.draft:
            matrix=draft_matrix(read(args.draft)["cells"],args.database)
        else:
            matrix,_,base_provenance=load_matrix(args.base,args.database)
            if base_provenance.get("board_lock"):
                old=base_provenance["board_lock"]
                if any(old.get(key)!=lock.get(key) for key in ("cols","rows","board_cols","board_rows","bead_mm")):
                    raise ValueError("此基础矩阵的规格与本版锁定规格不一致")
            if allowed is None:
                allowed=base_provenance.get("allowed_codes")
        if args.patches:
            matrix=replace_regions(matrix,args.database,read(args.patches),allowed_codes=allowed)
        result=write_native_art(matrix,args.database,lock,args.out,
                  artwork=image_argument(args.artwork) if args.artwork else None,
                  visible_reference=read(args.visible_reference) if args.visible_reference else None,
                  font_path=args.font,title=args.title,allowed_codes=allowed)
    except (ValueError,TypeError,KeyError,OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
