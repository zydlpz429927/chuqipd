"""Group explicitly observed near-identical source colors without repainting geometry."""
from __future__ import annotations

from functools import lru_cache
import math

from PIL import Image, ImageChops, ImageDraw

from mard_color_matcher import ciede2000, nearest_colors, rgb_to_lab


def source_box(box, size):
    width, height = size
    if (not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box)
        or not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height)):
        raise ValueError("统一用色的原图范围无效")
    return tuple(box)


def uniform_source_masks(source, empty, palette, policy, *, diagonal=False):
    if not isinstance(policy, dict) or not isinstance(policy.get("regions"), list) or not policy["regions"]:
        raise ValueError("统一用色需要至少一个已看过的色块或描边区域")
    exclusions = policy.get("protected_regions", [])
    if not isinstance(exclusions, list):
        raise ValueError("保护区域必须是原图范围列表")
    protected = Image.new("L", source.size)
    for exclusion in exclusions:
        protected.paste(255, source_box(exclusion, source.size))
    blocked = ImageChops.lighter(empty, protected)

    @lru_cache(maxsize=16384)
    def lab(rgb):
        return rgb_to_lab(rgb)

    for region in policy["regions"]:
        if not isinstance(region, dict) or not isinstance(region.get("name"), str) or not region["name"].strip():
            raise ValueError("请记录确认过的纯色色块或描边名称")
        box = source_box(region.get("source_region"), source.size)
        seed = region.get("seed")
        if (not isinstance(seed, list) or len(seed) != 2 or any(type(v) is not int for v in seed)
            or not (box[0] <= seed[0] < box[2] and box[1] <= seed[1] < box[3])):
            raise ValueError("代表色取样点必须在对应的原图区域内")
        x, y = seed
        if blocked.getpixel((x, y)):
            raise ValueError("代表色取样点在留空或保护范围内，请选纯色内部")
        reference = region.get("reference_pixel", seed)
        if (not isinstance(reference, list) or len(reference) != 2
            or any(type(v) is not int for v in reference)
            or not (0 <= reference[0] < source.width and 0 <= reference[1] < source.height)
            or blocked.getpixel(tuple(reference))):
            raise ValueError("共用取色点必须是原图内可见且未标为保护的像素")
        tolerance = region.get("max_delta_e00", 5)
        if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or not 0 <= tolerance <= 8:
            raise ValueError("统一用色只处理近色，色差上限应在 0 到 8 之间")
        rgb = source.getpixel(tuple(reference))[:3]
        representative = lab(rgb)
        code = nearest_colors(rgb, palette, top_n=1)[0]["色号"]
        patch = source.crop(box).convert("RGB")

        @lru_cache(maxsize=16384)
        def is_near(value):
            return ciede2000(lab(value), representative) <= tolerance

        if not is_near(source.getpixel((x, y))[:3]):
            raise ValueError("区域取样点与共用取色点色差太大，请核对原图")
        patch_pixels = patch.load()
        blocked_pixels = blocked.crop(box).load()
        mask = Image.new("L", patch.size)
        mask.putdata([
            int(not blocked_pixels[col, row] and is_near(patch_pixels[col, row]))
            for row in range(patch.height) for col in range(patch.width)
        ])
        origin = (x - box[0], y - box[1])
        if diagonal:
            # Preserve connected diagonal ink strokes without changing the default fill behavior.
            pixels = mask.load()
            pending = [origin]
            pixels[origin] = 2
            while pending:
                col, row = pending.pop()
                for yy in range(max(0, row-1), min(mask.height, row+2)):
                    for xx in range(max(0, col-1), min(mask.width, col+2)):
                        if pixels[xx, yy] == 1:
                            pixels[xx, yy] = 2
                            pending.append((xx, yy))
        else:
            ImageDraw.floodfill(mask, origin, 2)
        yield code, box, mask.point(lambda value: 255 if value == 2 else 0), protected
