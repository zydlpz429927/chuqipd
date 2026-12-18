"""Readable grid artwork preview drawn directly from real color-coded cells."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def render_grid_art(matrix, counts, path, *, cell=20, font_path=None, title=None):
    from image_to_bead_matrix import pattern_pixels
    if type(cell) is not int or cell < 8:
        raise ValueError("像素审稿格宽至少8像素")
    native=pattern_pixels(matrix)
    cols,rows=native.size
    margin,top=36,82
    width=max(520,cols*cell+margin*2)
    left=(width-cols*cell)//2
    legend_cols=max(1,(width-margin*2)//106)
    legend_rows=(len(counts)+legend_cols-1)//legend_cols
    footer=top+rows*cell+32
    image=Image.new("RGB",(width,footer+78+30*legend_rows),"#FBF9F7")
    pen=ImageDraw.Draw(image)
    def font(size):
        return ImageFont.truetype(str(font_path),size) if font_path else ImageFont.load_default(size=size)
    pen.text((margin,17),"初柒 CHU QI" if font_path else "CHU QI",font=font(24),fill="#422D3A")
    subtitle=f"{cols} × {rows} | {sum(counts.values()):,} beads | {len(counts)} colors"
    if font_path and title:
        subtitle=f"{title} · {cols}×{rows} 格 · {len(counts)} 色"
    caption=font(15)
    while subtitle and pen.textlength(subtitle,font=caption)>width-margin*2:
        subtitle=subtitle[:-1]
    pen.text((margin,51),subtitle,font=caption,fill="#705966")
    size=(cols*cell,rows*cell)
    area=Image.new("RGBA",size,"#F2EFEC")
    area.alpha_composite(native.resize(size,Image.Resampling.NEAREST))
    grid=Image.new("RGBA",size)
    lines=ImageDraw.Draw(grid)
    # Soft guides sit on the boundaries only; the inside of every bead stays exact.
    for x in range(1,cols):
        lines.line((x*cell,0,x*cell,size[1]-1),fill=(38,32,35,74 if x%10==0 else 28))
    for y in range(1,rows):
        lines.line((0,y*cell,size[0]-1,y*cell),fill=(38,32,35,74 if y%10==0 else 28))
    area.alpha_composite(grid)
    image.paste(area.convert("RGB"),(left,top))
    pen.rectangle((left-1,top-1,left+size[0],top+size[1]),outline="#6E6168")
    label=font(11)
    for x in range(0,cols,5):
        pen.text((left+x*cell+cell//2,top-9),str(x+1),font=label,fill="#705966",anchor="mm")
    for y in range(0,rows,5):
        pen.text((left-12,top+y*cell+cell//2),str(y+1),font=label,fill="#705966",anchor="mm")
    rgb={c["code"]:c["matched_hex"] for row in matrix for c in row if c["code"]!="EMPTY"}
    pen.text((margin,footer), "真实色号 / 用豆量" if font_path else "MARD reference codes",font=font(16),fill="#422D3A")
    for i,(code,count) in enumerate(sorted(counts.items(),key=lambda item:(-item[1],item[0]))):
        x=margin+(i%legend_cols)*106
        y=footer+28+(i//legend_cols)*30
        pen.rectangle((x,y,x+18,y+18),fill=rgb[code],outline="#8E8188")
        pen.text((x+23,y+2),f"{code} {count}",font=font(13),fill="#422D3A")
    note_y=footer+34+legend_rows*30
    pen.text((margin,note_y),"初柒 / 117148516 · 无编号像素稿" if font_path else "CHU QI / 117148516",font=font(15),fill="#705966")
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    image.save(path)
    geometry={"left":left,"top":top,"cell":cell,"width":cols,"height":rows,"path":str(path)}
    geometry["checked_cells"]=verify_grid_art(matrix,path,geometry)
    return geometry


def verify_grid_art(matrix,path,geometry):
    from image_to_bead_matrix import pattern_pixels
    native=pattern_pixels(matrix)
    left,top,cell=geometry["left"],geometry["top"],geometry["cell"]
    with Image.open(path) as saved:
        image=saved.convert("RGB")
    for y in range(native.height):
        for x in range(native.width):
            rgba=native.getpixel((x,y))
            expected=rgba[:3] if rgba[3] else (242,239,236)
            interior=image.crop((left+x*cell+1,top+y*cell+1,left+(x+1)*cell,top+(y+1)*cell))
            if interior.getcolors(maxcolors=1)!=[((cell-1)**2,expected)]:
                raise ValueError(f"无编号网格预览第{y+1}行第{x+1}列底色不一致")
    return native.width*native.height
