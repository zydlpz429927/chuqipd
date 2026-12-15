"""初柒：原创与已有IP分流。只编译图像任务，不绕过平台审核。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def compile_prompt(spec):
    mode = spec.get("mode")
    if mode not in ("independent_original", "existing_ip"):
        raise ValueError("只支持独立原创或已有IP；锁定原图制图不调用生图编译器")
    existing = spec.get("existing_character")
    if mode == "independent_original" and existing:
        raise ValueError("已有角色不能标成独立原创；请按已有IP处理，或重新设计独立角色")
    if mode == "existing_ip" and (not isinstance(existing, str) or not existing.strip()):
        raise ValueError("已有IP模式需如实记录角色，不隐藏姓名伪装原创")
    fields = ("subject", "action", "silhouette", "viewpoint", "composition", "shape_language", "palette")
    for key in fields:
        if not isinstance(spec.get(key), str) or not spec[key].strip():
            raise ValueError(f"设计方案缺少{key}；不要把空占位符送去生图")
    if mode == "existing_ip":
        lead = f"创作一张以{existing.strip()}为主题的视觉方案，按已有角色主题创作处理。"
    else:
        lead = "创作一张依据下列具体设计的新角色视觉方案。"
    text = lead + " ".join(spec[k].strip() for k in fields)
    text += (
        " 输出完整插画原图，保留清楚的线条、构图和关键细节。"
        " 此阶段不要做像素化处理，也不要绘制拼豆网格、色号或品牌页脚。"
    )
    # Deliberately do not copy prior chat, artist names, reference ledgers or compliance
    # boilerplate into the image request. This compiler does not identify IP from text.
    return {"brand":"初柒 CHU QI","account":"117148516","mode":mode,
            "prompt":text,"platform_review_status":"not_run",
            "role":"text_compilation_only_not_a_safety_or_originality_certificate"}


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description="初柒单方向生图提示词编译")
    ap.add_argument("--spec",required=True)
    args=ap.parse_args()
    try:
        print(json.dumps(compile_prompt(json.loads(Path(args.spec).read_text(encoding="utf-8"))),ensure_ascii=False,indent=2))
    except (ValueError,TypeError) as exc:
        ap.error(str(exc))
