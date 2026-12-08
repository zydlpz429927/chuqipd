#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
初柒 CHU QI MARD Color Matching Engine
V1.0 - RGB -> CIELAB(D65) -> CIEDE2000 ranking.
Important: database attachment colors are digital DOCX fill samples, not physical bead calibration.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from typing import Iterable

def _srgb_to_linear(v: float) -> float:
    x = max(0.0, min(255.0, float(v))) / 255.0
    return ((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92

def rgb_to_lab(rgb: Iterable[float]):
    r, g, b = (_srgb_to_linear(v) for v in rgb)
    # sRGB / D65, 2-degree observer
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750) / 1.00000
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883
    delta = 6 / 29
    def f(t):
        return t ** (1/3) if t > delta ** 3 else t / (3 * delta ** 2) + 4 / 29
    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))

def hex_to_rgb(value: str):
    s = value.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"无效HEX颜色：{value!r}")
    try:
        return tuple(int(s[i:i+2], 16) for i in (0, 2, 4))
    except ValueError as exc:
        raise ValueError(f"无效HEX颜色：{value!r}") from exc

def ciede2000(lab1, lab2):
    """CIEDE2000 color difference, Sharma et al. implementation."""
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    C1 = math.hypot(a1, b1)
    C2 = math.hypot(a2, b2)
    Cbar = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt((Cbar ** 7) / (Cbar ** 7 + 25 ** 7)))
    a1p = (1 + G) * a1
    a2p = (1 + G) * a2
    C1p = math.hypot(a1p, b1)
    C2p = math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360
    h2p = math.degrees(math.atan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    if C1p * C2p == 0:
        dhp = 0
    else:
        dh = h2p - h1p
        if dh > 180:
            dh -= 360
        elif dh < -180:
            dh += 360
        dhp = dh
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dhp / 2))
    Lbarp = (L1 + L2) / 2
    Cbarp = (C1p + C2p) / 2
    if C1p * C2p == 0:
        hbarp = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hbarp = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        hbarp = (h1p + h2p + 360) / 2
    else:
        hbarp = (h1p + h2p - 360) / 2
    T = (1
         - 0.17 * math.cos(math.radians(hbarp - 30))
         + 0.24 * math.cos(math.radians(2 * hbarp))
         + 0.32 * math.cos(math.radians(3 * hbarp + 6))
         - 0.20 * math.cos(math.radians(4 * hbarp - 63)))
    d_ro = 30 * math.exp(-(((hbarp - 275) / 25) ** 2))
    RC = 2 * math.sqrt((Cbarp ** 7) / (Cbarp ** 7 + 25 ** 7))
    SL = 1 + (0.015 * ((Lbarp - 50) ** 2)) / math.sqrt(20 + ((Lbarp - 50) ** 2))
    SC = 1 + 0.045 * Cbarp
    SH = 1 + 0.015 * Cbarp * T
    RT = -math.sin(math.radians(2 * d_ro)) * RC
    x = dLp / SL
    y = dCp / SC
    z = dHp / SH
    return math.sqrt(max(0.0, x*x + y*y + z*z + RT*y*z))

def load_palette(path, include_unverified=True):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    palette = []
    seen = set()
    for row in payload.get("records", []):
        code = row.get("色号") or row.get("code")
        hx = row.get("附件底色HEX") or row.get("source_hex")
        if not code or not hx or code in seen:
            continue
        rgb = hex_to_rgb(hx)
        palette.append({
            "code": code,
            "hex": "#" + hx.lstrip("#").upper(),
            "rgb": rgb,
            "lab": rgb_to_lab(rgb),
            "validation": "附件数字底色/非实物校准",
            "family": row.get("色系") or row.get("family", "")
        })
        seen.add(code)
    return palette

def nearest_colors(target_rgb, palette, top_n=5):
    if not palette:
        raise ValueError("数据库没有可用颜色值；不得自行生成或猜测色号。")
    target_lab = rgb_to_lab(target_rgb)
    ranked = []
    for item in palette:
        delta = ciede2000(target_lab, item["lab"])
        ranked.append({
            "色号": item["code"],
            "HEX": item["hex"],
            "RGB": list(item["rgb"]),
            "ΔE00": round(delta, 4),
            "验证状态": item["validation"],
            "色系": item["family"]
        })
    ranked.sort(key=lambda x: (x["ΔE00"], x["色号"]))
    return ranked[:max(1, int(top_n))]

def recommend_limited_palette(target_colors, palette, max_colors):
    """
    target_colors: [{"rgb":[r,g,b], "count": integer, "label": optional str}]
    Candidate selection uses each source color's nearest database color,
    aggregates weighted demand, then truncates to max_colors. Reassigns
    each target to the nearest selected color. This is a transparent
    baseline heuristic, not a globally optimal quantizer.
    """
    if max_colors < 1:
        raise ValueError("max_colors必须大于0")
    if not palette:
        raise ValueError("无有效数据库色值，停止匹配。")
    weighted = {}
    prepared = []
    for t in target_colors:
        rgb = t["rgb"]
        count = max(1, int(t.get("count", 1)))
        candidates = nearest_colors(rgb, palette, top_n=min(5, len(palette)))
        best = candidates[0]["色号"]
        weighted[best] = weighted.get(best, 0) + count
        prepared.append((t, count))
    selected_codes = [k for k, _ in sorted(weighted.items(), key=lambda kv: (-kv[1], kv[0]))[:max_colors]]
    selected = [p for p in palette if p["code"] in selected_codes]
    assignments = []
    for t, count in prepared:
        best = nearest_colors(t["rgb"], selected, top_n=1)[0]
        assignments.append({
            "来源颜色": t.get("label", ""),
            "来源RGB": list(t["rgb"]),
            "数量权重": count,
            "匹配色号": best["色号"],
            "匹配HEX": best["HEX"],
            "ΔE00": best["ΔE00"],
            "验证状态": best["验证状态"]
        })
    return {
        "算法说明": "按来源颜色最近候选色的使用权重选取受限色板，再重新分配；属于基线启发式算法。",
        "最大色数": max_colors,
        "实际选中色数": len(selected_codes),
        "选中色号": selected_codes,
        "映射": assignments,
        "警告": "当前数据库值为DOCX附件数字底色，不是实物测色；请完成实体校准后再用于采购和成品色彩承诺。"
    }

def main():
    parser = argparse.ArgumentParser(description="初柒MARD颜色匹配引擎")
    parser.add_argument("--database", required=True, help="MARD JSON数据库路径")
    parser.add_argument("--rgb", nargs=3, type=float, metavar=("R","G","B"))
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()
    palette = load_palette(args.database)
    if args.rgb:
        print(json.dumps(nearest_colors(args.rgb, palette, args.top), ensure_ascii=False, indent=2))
    else:
        parser.error("请提供 --rgb R G B")

if __name__ == "__main__":
    main()
