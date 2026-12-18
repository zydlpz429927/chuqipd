"""Produce and verify aligned, enlarged review crops covering every bead grid cell."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

from image_input import image_argument, open_image, require_visible_reference, sha256_input
from image_to_bead_matrix import matrix_fingerprint, pattern_pixels

TILE = 16
BACKGROUND = "#393E4A"


def region_boxes(cols, rows):
    for top in range(0,rows,TILE):
        for left in range(0,cols,TILE):
            yield (f"R{top+1:03d}-C{left+1:03d}",
                   [left,top,min(left+TILE,cols),min(top+TILE,rows)])


def review_identity(matrix, artwork, visible_reference, fit):
    if (artwork is None) == (visible_reference is None):
        raise ValueError("分区复核需提供实际原图，或已确认的聊天原图记录")
    if visible_reference is not None:
        require_visible_reference(visible_reference)
    return {
        "matrix_sha256":matrix_fingerprint(matrix), "rows":len(matrix), "cols":len(matrix[0]),
        "artwork_sha256":sha256_input(artwork) if artwork is not None else None,
        "visible_reference":visible_reference, "fit":fit, "tile_size":TILE,
    }


def comparison_sheet(pattern, artwork, box, fit):
    """Keep a one-cell context around each core tile and map source pixels directly."""
    cols, rows = pattern.size
    x0,y0,x1,y1 = box
    left,top,right,bottom = max(0,x0-1),max(0,y0-1),min(cols,x1+1),min(rows,y1+1)
    zoom = 24
    if artwork is not None:
        scale = min(cols/artwork.width,rows/artwork.height)
        fw,fh = (cols,rows) if fit == "stretch" else (
            max(1,round(artwork.width*scale)),max(1,round(artwork.height*scale)))
        offset_x,offset_y = (cols-fw)//2,(rows-fh)//2
        zoom = max(24,min(64,math.ceil(max(artwork.width/fw,artwork.height/fh))))
    width,height = (right-left)*zoom,(bottom-top)*zoom
    margin,gap,header = 12,16,65
    panel = max(240,width)
    sheet = Image.new("RGB",(panel*2+gap+margin*2,height+header+margin),"#F5F3F0")
    draw = ImageDraw.Draw(sheet)
    draw.text((margin,7),f"CHU QI  /  rows {y0+1}-{y1}, cols {x0+1}-{x1}",fill="#392B37")
    draw.text((margin,24),f"Context: rows {top+1}-{bottom}, cols {left+1}-{right}",fill="#392B37")
    label = "CHAT SOURCE - compare visible artwork" if artwork is None else "SOURCE"
    draw.text((margin,43),label,fill="#392B37")
    draw.text((margin+panel+gap,43),"PIXEL",fill="#392B37")
    overlay = Image.new("RGBA",(width,height),BACKGROUND)
    if artwork is not None:
        a,b,c,d = max(left,offset_x),max(top,offset_y),min(right,offset_x+fw),min(bottom,offset_y+fh)
        if a<c and b<d:
            crop = artwork.transform(((c-a)*zoom,(d-b)*zoom),Image.Transform.EXTENT,
                ((a-offset_x)*artwork.width/fw,(b-offset_y)*artwork.height/fh,
                 (c-offset_x)*artwork.width/fw,(d-offset_y)*artwork.height/fh),
                resample=Image.Resampling.BICUBIC)
            overlay.alpha_composite(crop,((a-left)*zoom,(b-top)*zoom))
    else:
        ImageDraw.Draw(overlay).text((10,10),f"Chat reference\nrows {top+1}-{bottom}\ncols {left+1}-{right}",fill="white")
    sheet.paste(overlay.convert("RGB"),(margin,header))
    crop = pattern.crop((left,top,right,bottom)).resize((width,height),Image.Resampling.NEAREST)
    pixel_bg = Image.new("RGBA",(width,height),BACKGROUND)
    pixel_bg.alpha_composite(crop)
    sheet.paste(pixel_bg.convert("RGB"),(margin+panel+gap,header))
    return sheet


def write_detail_review(matrix, output, *, artwork=None, visible_reference=None, fit="contain"):
    identity = review_identity(matrix,artwork,visible_reference,fit)
    pattern = pattern_pixels(matrix)
    original = None
    if artwork is not None:
        with open_image(artwork) as image:
            original = image.convert("RGBA")
    output = Path(output)
    output.mkdir(parents=True,exist_ok=False)
    records = []
    for region_id,box in region_boxes(*pattern.size):
        filename = region_id+".png"
        comparison_sheet(pattern,original,box,fit).save(output/filename)
        records.append({
            "id":region_id,"region":box,"image":filename,
            "image_sha256":sha256_input(output/filename),"status":"not_reviewed",
            "source_observation":None,"pixel_observation":None,"difference_observation":None,
            "repairs":[],"remaining_issues":[],
        })
    report = {**identity,"brand":"初柒 CHU QI","account":"117148516","regions":records}
    path = output/"detail_review.json"
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return path


def verify_detail_review(path, matrix, *, artwork=None, visible_reference=None, fit="contain"):
    """Check the complete current crop set and internal visual-review attestations."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    identity = review_identity(matrix,artwork,visible_reference,fit)
    if not isinstance(data,dict) or any(data.get(key) != value for key,value in identity.items()):
        raise ValueError("分区复核记录与本版原图、规格或最终矩阵不一致")
    pattern = pattern_pixels(matrix)
    expected = list(region_boxes(*pattern.size))
    records = data.get("regions")
    if not isinstance(records,list) or len(records)!=len(expected):
        raise ValueError("分区复核有漏区或重复，请逐区完成")
    original = None
    if artwork is not None:
        with open_image(artwork) as image:
            original = image.convert("RGBA")
    for (region_id,box),record in zip(expected,records):
        if not isinstance(record,dict) or record.get("id")!=region_id or record.get("region")!=box:
            raise ValueError("分区复核坐标有遗漏、重复或不符")
        if record.get("status")!="passed" or record.get("remaining_issues")!=[]:
            raise ValueError(f"{region_id} 尚未核对通过或存在待修细节")
        for key in ("source_observation","pixel_observation","difference_observation"):
            if not isinstance(record.get(key),str) or not record[key].strip():
                raise ValueError(f"{region_id} 缺少实际原图或像素稿观察")
        if record.get("image") != region_id+".png":
            raise ValueError(f"{region_id} 缺少对应的放大图")
        sheet = path.parent/record["image"]
        if sha256_input(sheet)!=record.get("image_sha256"):
            raise ValueError(f"{region_id} 放大图缺失或发生变化")
        candidate = comparison_sheet(pattern,original,box,fit)
        with Image.open(sheet) as saved:
            if saved.size!=candidate.size or saved.convert("RGB").tobytes()!=candidate.tobytes():
                raise ValueError(f"{region_id} 放大图与本版原图和矩阵不一致")
    return {"status":"all_regions_reviewed","regions":len(records),"covered_cells":pattern.width*pattern.height,
            "source_access":"visible_only" if artwork is None else "image_bytes",
            "review_sha256":sha256_input(path)}


def main():
    from prepare_construction import load_matrix
    parser=argparse.ArgumentParser(description="初柒：逐区同位置放大复核")
    for name in ("matrix","database","out"):
        parser.add_argument(f"--{name}",required=True)
    parser.add_argument("--artwork",help="已确认插画原图或待审阅原图；- 接图片流")
    args=parser.parse_args()
    try:
        matrix,_,provenance=load_matrix(args.matrix,args.database)
        original=image_argument(args.artwork) if args.artwork else None
        visible=provenance.get("visible_reference")
        if original is not None:
            expected=provenance.get("approved_artwork_sha256") or provenance.get("source_sha256")
            if expected and sha256_input(original)!=expected:
                raise ValueError("放大审阅的原图与矩阵绑定的原图版本不符")
        path=write_detail_review(matrix,args.out,artwork=original,visible_reference=visible,
                                 fit=provenance.get("fit","contain"))
    except (ValueError,TypeError,KeyError,OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({"detail_review":str(path)},ensure_ascii=False))


if __name__=="__main__":
    main()
