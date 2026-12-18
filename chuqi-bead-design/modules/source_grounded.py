"""初柒：先按源图颜色分区，再按实际覆盖面积投票；无形状生成或局部加权。"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw
from image_input import open_image
from mard_color_matcher import load_palette, nearest_colors
from uniform_source import uniform_source_masks


def empty_mask(image, policy=None):
    """Explicit alpha / border-near-white / all-near-white / seeded-white policies."""
    policy=policy or {"mode":"alpha"}
    if not isinstance(policy,dict):raise ValueError('背景策略必须为对象')
    mode=policy.get("mode","alpha")
    if mode not in ("alpha","border_nearwhite","all_nearwhite"):
        raise ValueError("背景模式必须为alpha、border_nearwhite或all_nearwhite")
    threshold=policy.get("threshold",235)
    chroma=policy.get("chroma",20)
    if type(threshold) is not int or not 0<=threshold<=255 or type(chroma) is not int or not 0<=chroma<=255:
        raise ValueError("背景阈值无效")
    rgba=image.convert("RGBA")
    alpha=policy.get("alpha_threshold",16)
    if type(alpha) is not int or not 1<=alpha<=255:
        raise ValueError("透明阈值无效")
    candidates=Image.new("L",rgba.size)
    transparent=Image.new("L",rgba.size)
    for y in range(rgba.height):
        for x in range(rgba.width):
            r,g,b,a=rgba.getpixel((x,y))
            if a<alpha:transparent.putpixel((x,y),255)
            if mode!="alpha" and min(r,g,b)>=threshold and max(r,g,b)-min(r,g,b)<=chroma:
                candidates.putpixel((x,y),1)
    if mode=="all_nearwhite":
        from PIL import ImageChops
        return ImageChops.lighter(Image.eval(candidates,lambda v:255 if v else 0),transparent)
    if mode=="border_nearwhite":
        borders=[(x,0) for x in range(rgba.width)]+[(x,rgba.height-1) for x in range(rgba.width)]
        borders += [(0,y) for y in range(rgba.height)]+[(rgba.width-1,y) for y in range(rgba.height)]
        seeds=policy.get("extra_white_seeds",[])
        for point in seeds:
            if not isinstance(point,list) or len(point)!=2 or any(type(v) is not int for v in point) or not (0<=point[0]<rgba.width and 0<=point[1]<rgba.height):
                raise ValueError("白色镂空种子必须是源图内的像素坐标")
            if candidates.getpixel(tuple(point))!=1:
                raise ValueError("白色镂空种子不在指定近白区域，拒绝擦除原图色块")
        for point in borders+[tuple(p) for p in seeds]:
            if candidates.getpixel(point)==1:ImageDraw.floodfill(candidates,point,2)
        visible_empty=Image.eval(candidates,lambda v:255 if v==2 else 0)
        # Alpha always wins, including transparent pixels with nonwhite RGB values.
        from PIL import ImageChops
        return ImageChops.lighter(visible_empty,transparent)
    return transparent


def voted_matrix(image_path,database_path,cols,rows,fit="contain",allowed_codes=None,background=None,
                 quantization_colors=128,uniform_regions=None,stroke_policy=None):
    if type(cols) is not int or type(rows) is not int or cols<1 or rows<1:
        raise ValueError("行列数无效")
    if fit not in ("contain","stretch"):raise ValueError("适配模式无效")
    if type(quantization_colors) is not int or not 2<=quantization_colors<=256:
        raise ValueError("源图分区颜色数必须为2到256")
    palette=load_palette(database_path)
    if allowed_codes is not None:
        requested=set(allowed_codes)
        if not requested or requested-{p['code'] for p in palette}:raise ValueError("锁定色板为空或含待核对色号")
        palette=[p for p in palette if p['code'] in requested]
    if not palette:raise ValueError("无真实可用色值")
    with open_image(image_path) as raw:source=raw.convert("RGBA")
    empty=empty_mask(source,background)
    rgb=source.convert("RGB")
    # Quantization is internal source segmentation; output codes remain database-only.
    labelled=rgb.quantize(colors=quantization_colors,method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE)
    color_table=labelled.getpalette()
    indices=labelled.getcolors(maxcolors=256)
    lookup={}
    for _,index in indices:
        value=tuple(color_table[index*3:index*3+3])
        lookup[index]=nearest_colors(value,palette,top_n=1)[0]['色号']
    source_labels=Image.new('L',source.size)
    supported_codes=set(lookup.values())
    reviewed_masks = ()
    if uniform_regions is not None:
        # The seed can match a real palette color absent from the quantized buckets.
        reviewed_masks = tuple(uniform_source_masks(source, empty, palette, uniform_regions))
        supported_codes.update(code for code, _, _, _ in reviewed_masks)
    if len(supported_codes) > 255:
        raise ValueError('本次映射超过 255 个实体色号，请缩小色板')
    codes=['EMPTY']+sorted(supported_codes)
    code_index={code:i for i,code in enumerate(codes)}
    # Integer labels only: source hue never becomes a geometric drawing instruction.
    for y in range(source.height):
        for x in range(source.width):
            source_labels.putpixel((x,y),0 if empty.getpixel((x,y)) else code_index[lookup[labelled.getpixel((x,y))]])
    uniform_labels = None
    protected = None
    if reviewed_masks:
        uniform_labels = Image.new('L', source.size)
        for code, box, mask, protected in reviewed_masks:
            index = code_index[code]
            other_color = uniform_labels.crop(box).point(lambda value: 255 if value and value != index else 0)
            if ImageChops.multiply(mask, other_color).getbbox():
                raise ValueError('两个统一用色区域要求同一位置使用不同色号')
            uniform_labels.paste(index, box, mask)
            source_labels.paste(index, box, mask)
    # Ignore codes not present after the explicit source-region mapping.
    active = {index for _, index in source_labels.getcolors()}
    scale=min(cols/source.width,rows/source.height)
    width,height=(cols,rows) if fit=='stretch' else (max(1,round(source.width*scale)),max(1,round(source.height*scale)))
    left,top=(cols-width)//2,(rows-height)//2

    def project(layer, fill=0):
        small=layer.resize((width,height),Image.Resampling.BOX)
        canvas=Image.new('L',(cols,rows),fill)
        canvas.paste(small,(left,top))
        return canvas

    def label_mask(labels,index):
        return labels.point([255 if i==index else 0 for i in range(256)])

    indexes = sorted(active | {0})
    scores = [(index, project(label_mask(source_labels,index),255 if index==0 else 0))
              for index in indexes]
    uniform_scores = []
    protected_cells = None
    if uniform_labels is not None:
        uniform_scores = [(index, project(label_mask(uniform_labels,index)))
                          for _, index in uniform_labels.getcolors() if index]
        protected_cells = project(protected)
    refs={p['code']:p for p in palette}
    matrix=[]
    for y in range(rows):
        line=[]
        for x in range(cols):
            weights=[(index,layer.getpixel((x,y))) for index,layer in scores]
            # On a tie favor a visible source color, but never multiply arbitrary roles.
            winner,_=max(weights,key=lambda item:(item[1],item[0]!=0,-item[0]))
            code=codes[winner]
            support={codes[i]:round(weight/255,6) for i,weight in weights if weight}
            cell={'row':y+1,'col':x+1,'code':code,'delta_e00':None,'source_support':support,'sampling_basis':'unweighted_source_label_area_vote'}
            if uniform_scores and not protected_cells.getpixel((x,y)):
                # Only bind cells dominated by a reviewed source region; leave mixed edges reviewable.
                for index, layer in uniform_scores:
                    if layer.getpixel((x,y)) >= 204:
                        cell['uniform_required_code'] = codes[index]
                        break
            if code!='EMPTY':cell.update(matched_hex=refs[code]['hex'],validation=refs[code]['validation'])
            line.append(cell)
        matrix.append(line)
    if stroke_policy is not None:
        from stroke_projection import project_strokes
        matrix = project_strokes(source, empty, palette, matrix, stroke_policy, fit)
    return matrix


def source_mixing(matrix, baseline):
    """Report source areas where the placed bead color covers at most half of its cell."""
    painted = mixed = 0
    for row, source_row in zip(matrix, baseline):
        for cell, source_cell in zip(row, source_row):
            code = cell['code']
            if code != 'EMPTY':
                painted += 1
                mixed += source_cell['source_support'].get(code, 0) <= .5
    return {'painted_cells': painted, 'low_coverage_cells': mixed,
            'needs_pixel_approval': 2 * mixed > painted}


def uniform_conflicts(matrix, baseline):
    conflicts = []
    for y, (actual, expected) in enumerate(zip(matrix, baseline), 1):
        for x, (cell, source_cell) in enumerate(zip(actual, expected), 1):
            for key in ('uniform_required_code', 'stroke_required_code'):
                required = source_cell.get(key)
                if required is not None and cell['code'] != required:
                    conflicts.append({'row': y, 'col': x, 'code': cell['code'], 'expected_code': required})
    return conflicts


def unsupported_cells(matrix,baseline,min_support=0.10):
    if len(matrix)!=len(baseline) or any(len(a)!=len(b) for a,b in zip(matrix,baseline)):
        raise ValueError("源图支持检查的矩阵尺寸不一致")
    failures=[]
    for y,(actual,expected) in enumerate(zip(matrix,baseline),1):
        for x,(cell,source_cell) in enumerate(zip(actual,expected),1):
            support=source_cell['source_support'].get(cell['code'],0)
            proven_stroke = cell['code'] == source_cell.get('stroke_required_code') and source_cell.get('stroke_source_pixels',0) > 0
            if support<min_support and not proven_stroke:
                failures.append({'row':y,'col':x,'code':cell['code'],'source_support':support,'source_winner':source_cell['code']})
    return failures


def preserve_source_feature(matrix,database_path,source_size,spec,fit='contain'):
    """Conservative projection of an observed thin feature, not a coordinate drawing.

    The caller must actually observe/name the feature. Only a real source-label
    contribution above the floor can replace a cell inside the declared source ROI.
    This is a low-resolution approximation and still requires visual review.
    """
    import copy
    required=('name','source_region','codes','min_support')
    if not isinstance(spec,dict) or any(k not in spec for k in required):raise ValueError('缺少实际源细节声明')
    if not isinstance(spec['name'],str) or not spec['name'].strip():raise ValueError('必须记录实际观察到的细节名称')
    box=spec['source_region'];width,height=source_size
    if not isinstance(box,list) or len(box)!=4 or any(type(v) is not int for v in box) or not (0<=box[0]<box[2]<=width and 0<=box[1]<box[3]<=height):raise ValueError('细节原图范围无效')
    minimum=spec['min_support']
    if not isinstance(minimum,(int,float)) or not .10<=minimum<=1:raise ValueError('细节覆盖阈值至少0.10，不得凭零依据画格')
    palette={p['code']:p for p in load_palette(database_path)}
    if not isinstance(spec['codes'],list) or not spec['codes'] or any(c!='EMPTY' and c not in palette for c in spec['codes']):raise ValueError('细节色号不在真实数据库中')
    rows,cols=len(matrix),len(matrix[0]);scale=min(cols/width,rows/height)
    fw,fh=(cols,rows) if fit=='stretch' else (max(1,round(width*scale)),max(1,round(height*scale)))
    left,top=(cols-fw)//2,(rows-fh)//2
    result=copy.deepcopy(matrix)
    for y,row in enumerate(result):
        for x,cell in enumerate(row):
            sx,sy=(x-left+.5)*width/fw,(y-top+.5)*height/fh
            if not (box[0]<=sx<box[2] and box[1]<=sy<box[3]):continue
            support=cell.get('source_support',{})
            code=max(spec['codes'],key=lambda c:support.get(c,0))
            if support.get(code,0)<minimum or code==cell['code']:continue
            previous=cell['code'];cell.update(code=code,delta_e00=None)
            if code=='EMPTY':cell.pop('matched_hex',None);cell.pop('validation',None)
            else:cell.update(matched_hex=palette[code]['hex'],validation=palette[code]['validation'])
            cell['manual_edit']={'previous_code':previous,'feature':spec['name'],'reason':'保留已观察的源细线/色点；仅投影真实源色覆盖，不绘制新轮廓','source_region':box,'source_support':support[code],'basis':'source_feature_projection_requires_visual_review'}
    return result
