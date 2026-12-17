"""初柒：从同一矩阵生成逐格色号图，网格内不叠水印、不重新取色。"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont


def cell_appearance(entry, focus_code=None):
    code = entry["code"]
    if code == "EMPTY":
        return (244, 243, 240), "0", "#A39A96"
    if focus_code is not None and code != focus_code:
        return (224, 224, 224), "", "#2A2125"
    rgb = tuple(bytes.fromhex(entry["matched_hex"].lstrip("#")))
    color = "white" if sum(a*b for a,b in zip(rgb, (.299,.587,.114))) < 140 else "#2A2125"
    return rgb, code, color


def render_construction(matrix,outfile,font_path,work_id,title,cell=36,status_label="复核候选",
                        *, row_start=1, col_start=1, color_counts=None, original=False, focus_code=None):
    if type(cell) is not int or cell<28:raise ValueError("施工图格宽至少28像素，确保格内色号可读")
    rows,cols=len(matrix),len(matrix[0])
    left,top=80,190
    width=max(760,left*2+cols*cell)
    legend_columns=(width-2*left)//114
    legend_rows=(len(color_counts or {})+legend_columns-1)//legend_columns
    bottom=180+legend_rows*30
    image=Image.new('RGB',(width,top+rows*cell+bottom),'#FFFDF9')
    draw=ImageDraw.Draw(image)
    font=ImageFont.truetype(str(font_path),max(11,cell//3))
    label=ImageFont.truetype(str(font_path),max(10,cell//3))
    headline=ImageFont.truetype(str(font_path),32)
    info=ImageFont.truetype(str(font_path),21)
    draw.text((left,23),f'初柒 CHU QI / {work_id}',font=headline,fill='#583045')
    display_title=title
    while display_title and draw.textlength(display_title, font=info)>width-2*left-24:
        display_title=display_title[:-1]
    if display_title!=title:
        display_title+='…'
    draw.text((left,72),display_title,font=info,fill='#583045')
    draw.text((left,108),f'{cols} × {rows} 格｜每格一豆｜0 留空｜{status_label}',font=info,fill='#755362')
    for y,row in enumerate(matrix):
        for x,entry in enumerate(row):
            rgb,text,color=cell_appearance(entry,focus_code)
            x0,y0=left+x*cell,top+y*cell
            draw.rectangle((x0,y0,x0+cell-1,y0+cell-1),fill=rgb)
            box=draw.textbbox((0,0),text,font=font)
            if box[2]-box[0]>cell-4:raise ValueError("色号超出格宽，请增大格子")
            draw.text((x0+(cell-box[2]-box[0])/2,y0+(cell-box[3]-box[1])/2),text,font=font,fill=color)
    for x in range(cols+1):
        major=(col_start-1+x)%10==0 or x in (0,cols)
        draw.line((left+x*cell,top,left+x*cell,top+rows*cell),fill='#5E4953' if major else '#B9AEAF',width=2 if major else 1)
        if x<cols:
            for label_y in (top-18,top+rows*cell+14):
                draw.text((left+x*cell+cell/2,label_y),str(col_start+x),font=label,fill='#5E4953',anchor='mm')
    for y in range(rows+1):
        major=(row_start-1+y)%10==0 or y in (0,rows)
        draw.line((left,top+y*cell,left+cols*cell,top+y*cell),fill='#5E4953' if major else '#B9AEAF',width=2 if major else 1)
        if y<rows:
            for label_x in (left-25,left+cols*cell+25):
                draw.text((label_x,top+y*cell+cell/2),str(row_start+y),font=label,fill='#5E4953',anchor='mm')
    # The visible watermark belongs outside the cell colors and code glyphs.
    footer=top+rows*cell+35
    brand='初柒原创' if original else '初柒制图'
    draw.text((left,footer),f'{brand} · 账号117148516 · 未经授权禁止转载、搬运及商用',font=ImageFont.truetype(str(font_path),18),fill='#755362')
    note = (f'只摆标有 {focus_code} 的格。浅灰格稍后摆，0 留空。' if focus_code else
            '色块及色号取自同一矩阵。色值依据 MARD 附件参考色板。')
    draw.text((left,footer+35),note,font=ImageFont.truetype(str(font_path),18),fill='#755362')
    if color_counts is not None:
        legend=ImageFont.truetype(str(font_path),15)
        legend_title = (f'本板该色 {color_counts[focus_code]} 颗' if focus_code else
                        f'本板 {sum(color_counts.values())} 颗 · {len(color_counts)} 色')
        draw.text((left,footer+68),legend_title,font=legend,fill='#583045')
        rgb_by_code={entry['code']:tuple(bytes.fromhex(entry['matched_hex'].lstrip('#')))
                     for row in matrix for entry in row if entry['code']!='EMPTY'}
        for i,(code,count) in enumerate(color_counts.items()):
            x=left+(i%legend_columns)*114
            y=footer+98+(i//legend_columns)*30
            draw.rectangle((x,y+3,x+11,y+14),fill=rgb_by_code[code],outline='#9F9196')
            draw.text((x+17,y),f'{code} {count}',font=legend,fill='#583045')
    outfile=Path(outfile);outfile.parent.mkdir(parents=True,exist_ok=True);image.save(outfile)
    return {'path':str(outfile),'left':left,'top':top,'cell':cell,'rows':rows,'cols':cols,
            'row_start':row_start,'col_start':col_start,'watermark_outside_grid':True,'focus_code':focus_code}


def verify_construction(matrix,path,geometry,font_path):
    """Check actual saved cell fill + code glyphs against the matrix (not general OCR)."""
    with Image.open(path) as raw:image=raw.convert('RGB')
    s=geometry['cell'];left=geometry['left'];top=geometry['top']
    if type(s) is not int or s < 28 or left < 0 or top < 0 or image.width < left+len(matrix[0])*s or image.height < top+len(matrix)*s:
        raise ValueError("施工图画布缺少完整网格或格宽不足")
    font=ImageFont.truetype(str(font_path),max(11,s//3))
    for y,row in enumerate(matrix):
        for x,entry in enumerate(row):
            rgb,text,color=cell_appearance(entry,geometry.get("focus_code"))
            expected=Image.new('RGB',(s,s),rgb);draw=ImageDraw.Draw(expected)
            box=draw.textbbox((0,0),text,font=font)
            draw.text(((s-box[2]-box[0])/2,(s-box[3]-box[1])/2),text,font=font,fill=color)
            actual=image.crop((left+x*s+3,top+y*s+3,left+(x+1)*s-3,top+(y+1)*s-3))
            if actual.tobytes()!=expected.crop((3,3,s-3,s-3)).tobytes():
                raise ValueError(f'施工图第{y+1}行第{x+1}列的色块或字形与矩阵不一致')
    return {'checked_cells':sum(len(row) for row in matrix),'status':'cell_fill_and_glyph_checked','general_ocr':False}
