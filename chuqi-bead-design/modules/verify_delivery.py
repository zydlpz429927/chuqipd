"""初柒：原图/母版锁定、矩阵/CSV/像素图一致性与人工细节审阅凭据检查。

Pass means these specific checks passed, not semantic perfection, app import compatibility,
brand-layout verification or a legal/originality certificate. No network or generation.
"""
from __future__ import annotations
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from PIL import Image
from board_spec import check_canvas, require_board_lock
from image_input import image_argument, open_image, require_visible_reference, sha256_input as sha
from image_to_bead_matrix import PIPELINE_VERSION, build_matrix, matrix_fingerprint
from mard_color_matcher import load_palette


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(matrix_path, csv_path, pattern_path, source_path, database_path, review_path, *,
           strict_original=False, construction_path=None, font_path=None, cell_size=36,
           approved_artwork=None):
    result={"brand":"初柒 CHU QI","account":"117148516","status":"blocked","errors":[],
            "scope":"matrix_csv_pattern_source_binding_and_manual_review_attestation",
            "semantic_fidelity":"human_review_not_automatically_proven",
            "outside_scope":["品牌施工图排版/格内文字逐格OCR","PDF/XLSX一致性","豆好拼实测","实物颜色/强度","原创及平台审核认证"]}
    try:
        data=json.loads(Path(matrix_path).read_text(encoding="utf-8"))
        require(isinstance(data,dict),"矩阵文件必须为对象")
        rows, cols=data.get("rows"),data.get("cols")
        require(type(rows) is int and type(cols) is int and rows > 0 and cols > 0,"行列数无效")
        matrix=data.get("matrix")
        require(isinstance(matrix,list) and len(matrix)==rows and all(isinstance(row,list) and len(row)==cols for row in matrix),"矩阵尺寸与声明不符")
        palette={p["code"]:p for p in load_palette(database_path)}
        counts=Counter()
        for y,row in enumerate(matrix,1):
            for x,cell in enumerate(row,1):
                require(isinstance(cell,dict) and type(cell.get("row")) is int and type(cell.get("col")) is int and cell.get("row")==y and cell.get("col")==x,"矩阵坐标与实际位置不符")
                code=cell.get("code")
                require(isinstance(code,str),"色号必须为字符串")
                if code=="EMPTY":
                    require(not cell.get("matched_hex"),"空白格带有实体豆颜色")
                else:
                    require(code in palette,"色号无真实可用值，含未知色号或待核对H1")
                    require(cell.get("matched_hex")==palette[code]["hex"],"色号与实际HEX不符")
                    counts[code]+=1
        fingerprint=matrix_fingerprint(matrix)
        require(data.get("matrix_sha256")==fingerprint,"矩阵指纹失效")
        require(data.get("color_counts")==dict(counts),"颜色统计与矩阵不符")
        require(data.get("non_empty_beads")==sum(counts.values()) and data.get("empty_cells")==rows*cols-sum(counts.values()),"总豆数或留空数不符")
        provenance=data.get("provenance",{})
        require(isinstance(provenance,dict),"原图锁定记录格式无效")
        require(provenance.get("source_sha256")==sha(source_path),"锁定原图已改变或缺少原图指纹")
        require(provenance.get("database_sha256")==sha(database_path),"色卡已改变或缺少色卡指纹")
        sampling=provenance.get("sampling")
        require(sampling in ("box","nearest","exact","palette_vote","locked") and provenance.get("fit") in ("contain","stretch"),"缺少明确采样/适配模式，不能确定原图转换依据")
        if strict_original:
            require(sampling=="locked","一比一正式交付要求locked原图；插画缩格结果保留为候选")
            require(construction_path and font_path,"必须提供实际施工PNG及所用字体，逐格核对色块与编号")
        board_lock = None
        artwork_sha = None
        visible_reference = None
        if "visible_reference" in provenance:
            visible_reference = require_visible_reference(provenance["visible_reference"])
            require(sampling == "locked" and provenance.get("approved_artwork_sha256") is None and approved_artwork is None,
                    "可见原图路线必须以像素母版核对，不得冒报原图文件")
            require(strict_original, "可见原图路线需核对实际施工图和最终像素母版")
            result["outside_scope"].append("聊天原图原始像素和源色色差的自动核对")
            result.update(source_access="visible_only", visible_reference=visible_reference)
        if "board_lock" in provenance or visible_reference is not None or (
            strict_original and provenance.get("pipeline_version") in ("6.1", "6.2", "6.4", "6.5", PIPELINE_VERSION)
        ):
            board_lock = require_board_lock(provenance.get("board_lock"), cols, rows)
            require(provenance["fit"] == "contain", "锁定规格后禁止拉伸")
            if visible_reference is None:
                artwork = approved_artwork if sampling == "locked" else source_path
                require(artwork is not None, "请提供已确认的插画原图，以便核对规格和版本")
                artwork_sha = sha(artwork)
                require(artwork_sha == provenance.get("approved_artwork_sha256"), "已确认的插画原图版本不符")
                check_canvas(artwork, board_lock)
        allowed=provenance.get("allowed_codes")
        if allowed is not None:
            require(isinstance(allowed,list) and bool(allowed) and all(isinstance(c,str) and c in palette for c in allowed),"锁定色板无效")
            require(set(counts)<=set(allowed),"最终修补引入了锁定色板之外的颜色")
        if sampling in ("exact","locked"):
            baseline=build_matrix(source_path,database_path,cols,rows,fit=provenance["fit"],sampling=sampling,allowed_codes=allowed,max_delta_e00=provenance.get("max_delta_e00"),background=provenance.get("background"))
            require(matrix_fingerprint(baseline)==fingerprint,f"{sampling}读格结果被改变，不能以人工审阅代替逐格一致")
        if sampling=="palette_vote":
            from source_grounded import source_mixing, uniform_conflicts, voted_matrix, unsupported_cells
            baseline=voted_matrix(source_path,database_path,cols,rows,fit=provenance['fit'],allowed_codes=allowed,background=provenance.get('background'),quantization_colors=provenance.get('quantization_colors',128),uniform_regions=provenance.get('uniform_regions'),stroke_policy=provenance.get('stroke_policy'))
            if provenance.get("stroke_policy") is not None:
                from stroke_projection import stroke_summary
                stroke_review = stroke_summary(baseline)
                require(not stroke_review["conflicts"], "细线抢格或与保护区域冲突，请先修订并复核像素稿")
                result["stroke_review"] = stroke_review
            conflicts=uniform_conflicts(matrix,baseline)
            require(not conflicts,f"平涂或描边混入其他色号：{conflicts[:3]}")
            conflicts=unsupported_cells(matrix,baseline)
            require(not conflicts,f"存在没有足够原图颜色依据的改格：{conflicts[:3]}")
            result['source_mixing'] = source_mixing(matrix, baseline)
        with Path(csv_path).open(encoding="utf-8-sig",newline="") as f:
            flat=list(csv.DictReader(f))
        require(len(flat)==rows*cols,"CSV格数不完整")
        seen=set()
        for cell in flat:
            y,x=int(cell["row"]),int(cell["col"])
            require(1<=y<=rows and 1<=x<=cols and (y,x) not in seen,"CSV坐标越界或重复")
            seen.add((y,x))
            target=matrix[y-1][x-1]
            require(cell["code"]==target["code"] and (cell.get("matched_hex") or None)==target.get("matched_hex"),"CSV与矩阵逐格不一致")
        with Image.open(pattern_path) as raw:
            picture=raw.convert("RGBA")
        if strict_original:
            require(picture.size==(cols,rows),"正式纯净PNG必须为一像素一格")
        require(picture.width % cols==0 and picture.height % rows==0 and picture.width//cols==picture.height//rows and picture.width>=cols,"图案预览尺寸不对应整数方格")
        scale=picture.width//cols
        for y in range(picture.height):
            for x in range(picture.width):
                cell=matrix[y//scale][x//scale]
                pixel=picture.getpixel((x,y))
                if cell["code"]=="EMPTY":
                    require(pixel[3]==0,"图案把EMPTY画成了实体颜色或半透明")
                else:
                    require(pixel==palette[cell["code"]]["rgb"]+(255,),"图案像素与最终矩阵不一致")
        review=json.loads(Path(review_path).read_text(encoding="utf-8"))
        require(isinstance(review,dict),"细节审阅文件格式无效")
        require(review.get("source_sha256")==sha(source_path) and review.get("final_matrix_sha256")==fingerprint,"细节审阅不是针对当前原图与最终母版")
        require(review.get("pattern_sha256")==sha(pattern_path),"细节审阅对应的预览已改变")
        require(review.get("source_original_confirmed") is True,"原图未确认")
        if visible_reference is not None:
            require(review.get("visible_reference") == visible_reference, "复核记录不是针对当前已确认的聊天原图")
        if board_lock is not None:
            require(review.get("board_lock") == board_lock and
                    review.get("approved_artwork_sha256") == artwork_sha,
                    "复核记录的规格或插画原图与当前版本不一致")
            result.update(board_lock=board_lock, approved_artwork_sha256=artwork_sha)
        needs_pixel_approval = result.get('source_mixing', {}).get('needs_pixel_approval', False)
        if needs_pixel_approval:
            approval = review.get('pixel_preview_approval')
            require(isinstance(approval, dict) and approval.get('matrix_sha256') == fingerprint
                    and approval.get('pattern_sha256') == sha(pattern_path)
                    and isinstance(approval.get('user_message'), str) and approval['user_message'].strip(),
                    "多数实体格的选用颜色在原图中覆盖至多一半。请核对结构化像素预览并记录用户对这一版的确认")
            result['matrix_file_sha256'] = sha(matrix_path)
        require(isinstance(review.get("reviewed_by"),str) and review["reviewed_by"].strip(),"缺少实际审阅者记录")
        required=review.get("required_feature_ids")
        require(isinstance(required,list) and bool(required) and all(isinstance(i,str) and i.strip() for i in required) and len(set(required))==len(required),"关键特征清单为空或重复，不能省略五官审阅")
        features=review.get("features")
        require(isinstance(features,list) and all(isinstance(f,dict) for f in features),"特征审阅格式无效")
        ids=[f.get("id") for f in features]
        require(all(isinstance(i,str) for i in ids),"细节编号格式无效")
        require(len(ids)==len(required) and len(set(ids))==len(ids) and set(ids)==set(required),"关键特征有漏检或重复")
        require(not review.get("accepted_simplifications"),"有接受简化项，只能按简化交付，不能通过严格保真门禁")
        region_artwork=approved_artwork if sampling=="locked" and approved_artwork is not None else source_path
        with open_image(region_artwork) as original:
            width,height=original.size
        for feature in features:
            require(feature.get("status")=="passed","关键细节失败、未核对或仅声称已修补")
            require(isinstance(feature.get("source_observation"),str) and feature["source_observation"].strip(),"缺少原图实际细节观察")
            if strict_original or needs_pixel_approval:
                observation=feature.get("result_observation")
                require(isinstance(observation,str) and observation.strip(),"请记录施工稿中实际看到的细节")
            region=feature.get("source_region")
            require(isinstance(region,list) and len(region)==4 and all(type(v) is int for v in region) and 0<=region[0]<region[2]<=width and 0<=region[1]<region[3]<=height,"原图局部坐标无效")
            evidence=feature.get("evidence")
            require(isinstance(evidence,dict) and isinstance(evidence.get("path"),str) and bool(evidence["path"]),"缺少实际局部对照凭据")
            path=Path(review_path).parent/evidence["path"]
            require(path.is_file() and sha(path)==evidence.get("sha256"),"局部审阅凭据缺失或已改变")
            with Image.open(path) as proof:
                proof.verify()
        if provenance.get("pipeline_version") in ("6.5",PIPELINE_VERSION) or review.get("detail_review") is not None:
            from review_detail_regions import verify_detail_review
            detail_path=review.get("detail_review")
            require(isinstance(detail_path,str) and detail_path.strip(),"缺少本版逐区放大复核记录")
            result["detail_review"]=verify_detail_review(
                Path(review_path).parent/detail_path,matrix,
                artwork=None if visible_reference is not None else region_artwork,
                visible_reference=visible_reference,fit=provenance["fit"])
            result["matrix_file_sha256"]=sha(matrix_path)
        status="scoped_checks_passed"
        if strict_original:
            from render_construction import verify_construction
            construction=verify_construction(matrix,construction_path,{"cell":cell_size,"left":80,"top":190},font_path)
            result["construction"]=construction
            result["checked_files_sha256"] = {
                "original": sha(source_path), "matrix": sha(matrix_path), "csv": sha(csv_path),
                "pure_png": sha(pattern_path), "construction": sha(construction_path), "review": sha(review_path)
            }
            result["outside_scope"].remove("品牌施工图排版/格内文字逐格OCR")
            result["outside_scope"].append("品牌页眉页脚及其他版式的目视检查")
            if visible_reference is not None:
                result["checked_files_sha256"]["pixel_master"] = result["checked_files_sha256"].pop("original")
                status="locked_visual_checks_passed"
            else:
                status="locked_original_checks_passed"
        result.update(status=status,matrix_sha256=fingerprint,source_sha256=sha(source_path),checked_cells=rows*cols,manual_feature_records=len(features))
    except (ValueError,TypeError,KeyError,IndexError,OSError) as exc:
        result["errors"].append(str(exc))
    return result


def main():
    ap=argparse.ArgumentParser(description="初柒正式制图前的限定范围一致性门禁")
    for name in ("matrix","csv","pattern","database","review","report"):
        ap.add_argument("--"+name,required=True)
    ap.add_argument("--source",required=True,help="本地原图路径，或用 - 读取输入流中的原始附件图片")
    ap.add_argument("--strict-original",action="store_true",help="一比一正式交付检查，要求锁定原图、纯净图和实际施工图")
    ap.add_argument("--approved-artwork",help="带规格锁定的像素母版所对应的已确认插画原图")
    ap.add_argument("--construction")
    ap.add_argument("--font")
    ap.add_argument("--cell-size",type=int,default=36)
    args=ap.parse_args()
    try:
        if args.source == "-" and args.approved_artwork == "-":
            raise ValueError("单个输入流只能传一张图片，另一张使用程序已有的临时文件或路径")
        source = image_argument(args.source)
        approved_artwork = image_argument(args.approved_artwork) if args.approved_artwork else None
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    result=verify(args.matrix,args.csv,args.pattern,source,args.database,args.review,strict_original=args.strict_original,construction_path=args.construction,font_path=args.font,cell_size=args.cell_size,approved_artwork=approved_artwork)
    Path(args.report).parent.mkdir(parents=True,exist_ok=True)
    Path(args.report).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result["status"] in ("scoped_checks_passed","locked_original_checks_passed","locked_visual_checks_passed") else 2)


if __name__=="__main__":
    main()
