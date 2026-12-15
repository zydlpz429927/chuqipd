"""初柒：从同一矩阵生成逐格色号图，网格内不叠水印、不重新取色。"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont


def render_construction(matrix,outfile,font_path,work_id,title,cell=36,status_label="复核候选"):
    if type(cell) is not int or cell<28:raise ValueError("施工图格宽至少28像素，确保格内色号可读")
    rows,cols=len(matrix),len(matrix[0])
    left,top,bottom=80,190,180
    image=Image.new('RGB',(left*2+cols*cell,top+rows*cell+bottom),'#FFFDF9')
    draw=ImageDraw.Draw(image)
    font=ImageFont.truetype(str(font_path),max(11,cell//3))
    label=ImageFont.truetype(str(font_path),max(10,cell//3))
    headline=ImageFont.truetype(str(font_path),32)
    draw.text((left,25),f'初柒 CHU QI / {work_id} / {title}',font=headline,fill='#583045')
    draw.text((left,82),f'{cols} × {rows} 格｜每格一豆｜0 留空｜逐格真实色号｜{status_label}',font=ImageFont.truetype(str(font_path),21),fill='#755362')
    for y,row in enumerate(matrix):
        for x,entry in enumerate(row):
            rgb=(244,243,240) if entry['code']=='EMPTY' else tuple(bytes.fromhex(entry['matched_hex'].lstrip('#')))
            x0,y0=left+x*cell,top+y*cell
            draw.rectangle((x0,y0,x0+cell-1,y0+cell-1),fill=rgb)
            text='0' if entry['code']=='EMPTY' else entry['code']
            color='#A39A96' if entry['code']=='EMPTY' else ('white' if sum(a*b for a,b in zip(rgb,(.299,.587,.114)))<140 else '#2A2125')
            box=draw.textbbox((0,0),text,font=font)
            if box[2]-box[0]>cell-4:raise ValueError("色号超出格宽，请增大格子")
            draw.text((x0+(cell-box[2]-box[0])/2,y0+(cell-box[3]-box[1])/2),text,font=font,fill=color)
    for x in range(cols+1):
        draw.line((left+x*cell,top,left+x*cell,top+rows*cell),fill='#5E4953' if x%10==0 else '#B9AEAF',width=2 if x%10==0 else 1)
        if x<cols:draw.text((left+x*cell+cell/2,top-18),str(x+1),font=label,fill='#5E4953',anchor='mm')
    for y in range(rows+1):
        draw.line((left,top+y*cell,left+cols*cell,top+y*cell),fill='#5E4953' if y%10==0 else '#B9AEAF',width=2 if y%10==0 else 1)
        if y<rows:draw.text((left-25,top+y*cell+cell/2),str(y+1),font=label,fill='#5E4953',anchor='mm')
    # The visible watermark belongs outside the cell colors and code glyphs.
    footer=top+rows*cell+35
    draw.text((left,footer),'初柒制图 · 账号117148516 · 未经授权禁止转载、搬运及商用',font=ImageFont.truetype(str(font_path),22),fill='#755362')
    draw.text((left,footer+40),'色块及色号取自同一矩阵。色值依据 MARD 附件参考色板。',font=ImageFont.truetype(str(font_path),18),fill='#755362')
    outfile=Path(outfile);outfile.parent.mkdir(parents=True,exist_ok=True);image.save(outfile)
    return {'path':str(outfile),'left':left,'top':top,'cell':cell,'rows':rows,'cols':cols,'watermark_outside_grid':True}


def verify_construction(matrix,path,geometry,font_path):
    """Check actual saved cell fill + code glyphs against the matrix (not general OCR)."""
    with Image.open(path) as raw:image=raw.convert('RGB')
    s=geometry['cell'];left=geometry['left'];top=geometry['top']
    if type(s) is not int or s < 28 or left < 0 or top < 0 or image.width < left+len(matrix[0])*s or image.height < top+len(matrix)*s:
        raise ValueError("施工图画布缺少完整网格或格宽不足")
    font=ImageFont.truetype(str(font_path),max(11,s//3))
    for y,row in enumerate(matrix):
        for x,entry in enumerate(row):
            rgb=(244,243,240) if entry['code']=='EMPTY' else tuple(bytes.fromhex(entry['matched_hex'].lstrip('#')))
            expected=Image.new('RGB',(s,s),rgb);draw=ImageDraw.Draw(expected)
            text='0' if entry['code']=='EMPTY' else entry['code']
            color='#A39A96' if entry['code']=='EMPTY' else ('white' if sum(a*b for a,b in zip(rgb,(.299,.587,.114)))<140 else '#2A2125')
            box=draw.textbbox((0,0),text,font=font)
            draw.text(((s-box[2]-box[0])/2,(s-box[3]-box[1])/2),text,font=font,fill=color)
            actual=image.crop((left+x*s+3,top+y*s+3,left+(x+1)*s-3,top+(y+1)*s-3))
            if actual.tobytes()!=expected.crop((3,3,s-3,s-3)).tobytes():
                raise ValueError(f'施工图第{y+1}行第{x+1}列的色块或字形与矩阵不一致')
    return {'checked_cells':sum(len(row) for row in matrix),'status':'cell_fill_and_glyph_checked','general_ocr':False}
