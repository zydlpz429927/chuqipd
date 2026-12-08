"""初柒 CHU QI | account 117148516 | V4.3: local repetition review aid.

Compare supplied design records and local images only. No network, image scraping,
background removal, automatic history registration, or copyright determination.
Pillow is optional for plan-only checks and required for visual checks.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import unicodedata
from pathlib import Path

DIMENSIONS = ("silhouette", "action", "viewpoint", "composition", "negative_space", "shape_language")


def canonical(value):
    """Normalize labels, not their meanings. Human review must check semantics."""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def structure(candidate):
    fields = candidate.get("structure", {})
    if not isinstance(fields, dict):
        return None
    if any(not isinstance(fields.get(k), str) or not fields[k].strip() for k in DIMENSIONS):
        return None
    return {key: canonical(fields[key]) for key in DIMENSIONS}


def _dhash(image):
    from PIL import Image
    small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    data = list(small.tobytes())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (data[y * 9 + x] > data[y * 9 + x + 1])
    return bits


def image_features(path):
    from PIL import Image, ImageOps
    path = Path(path)
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    with Image.open(path) as source:
        source.load()
        rgba = ImageOps.exif_transpose(source).convert("RGBA")
    pixel_hash = hashlib.sha256(str(rgba.size).encode() + rgba.tobytes()).hexdigest()
    alpha = rgba.getchannel("A")
    # Only genuine alpha transparency supplies a foreground mask. White is not EMPTY.
    has_transparency = alpha.getextrema()[0] < 255
    if has_transparency:
        bounds = alpha.point(lambda a: 255 if a > 16 else 0).getbbox()
        if bounds is None:
            raise ValueError("Image has no visible foreground")
        rgba = rgba.crop(bounds)
    visual = []
    for bg in ("white", "black"):
        canvas = Image.new("RGBA", rgba.size, bg)
        canvas.alpha_composite(rgba)
        canvas = ImageOps.pad(canvas.convert("RGB"), (64, 64), color=bg)
        visual.append((_dhash(canvas), _dhash(ImageOps.mirror(canvas))))
    masks = None
    if has_transparency:
        mask = ImageOps.pad(rgba.getchannel("A"), (32, 32), method=Image.Resampling.NEAREST, color=0)
        masks = []
        for variant in (mask, ImageOps.mirror(mask)):
            masks.append(tuple(v > 16 for v in variant.tobytes()))
    return {"file_sha256": file_hash, "pixel_sha256": pixel_hash, "visual": visual, "masks": masks}


def compare_images(first, second, dhash_threshold=6, mask_threshold=0.94):
    if first["file_sha256"] == second["file_sha256"]:
        return {"kind": "identical_file", "requires_review": True}
    if first["pixel_sha256"] == second["pixel_sha256"]:
        return {"kind": "identical_pixels", "requires_review": True}
    distances = [
        (a ^ b).bit_count()
        for left, right in zip(first["visual"], second["visual"])
        for a in left for b in right
    ]
    distance = min(distances)
    max_iou = None
    if first["masks"] is not None and second["masks"] is not None:
        scores = []
        for left in first["masks"]:
            for right in second["masks"]:
                intersection = sum(a and b for a, b in zip(left, right))
                union = sum(a or b for a, b in zip(left, right))
                scores.append(intersection / union if union else 0.0)
        max_iou = max(scores)
    flagged = distance <= dhash_threshold or (max_iou is not None and max_iou >= mask_threshold)
    return {"kind": "visual_similarity_hint" if flagged else "no_local_visual_hint",
            "requires_review": flagged, "minimum_dhash_distance_64bits": distance,
            "maximum_alpha_mask_iou": round(max_iou, 4) if max_iou is not None else None}


def evaluate(record, history=None, base=Path("."), history_base=None):
    if not isinstance(record, dict):
        raise ValueError("Record must be a JSON object")
    candidates = record.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("At least one candidate is required")
    if any(not isinstance(c, dict) or not isinstance(c.get("id"), str) or not c["id"].strip() for c in candidates):
        raise ValueError("Candidates need nonempty string IDs")
    if len({c["id"] for c in candidates}) != len(candidates):
        raise ValueError("Candidate IDs must be unique")
    minimum = record.get("min_structure_changes", 3)
    if type(minimum) is not int or not 0 <= minimum <= len(DIMENSIONS):
        raise ValueError("min_structure_changes must be an integer from 0 to 6")
    findings, comparisons, image_results = [], [], []
    if record.get("stage", "plan") not in ("plan", "image"):
        raise ValueError("stage must be plan or image")
    for candidate in candidates:
        if structure(candidate) is None:
            findings.append({"code": "insufficient_structure_data", "candidate": candidate["id"]})
    history_candidates = []
    if history is not None:
        if not isinstance(history, dict) or not isinstance(history.get("records"), list):
            raise ValueError("History must have a records array")
        for index, past in enumerate(history["records"]):
            if not isinstance(past, dict) or not isinstance(past.get("candidates"), list):
                findings.append({"code": "invalid_history_record", "history_index": index})
                continue
            if past.get("is_demo"):
                findings.append({"code": "demo_history_excluded", "history_index": index})
                continue
            for candidate in past["candidates"]:
                if not isinstance(candidate, dict) or not isinstance(candidate.get("id"), str):
                    findings.append({"code": "invalid_history_candidate", "history_index": index})
                    continue
                if structure(candidate) is None:
                    findings.append({"code": "insufficient_history_structure", "history_index": index, "candidate": candidate["id"]})
                history_candidates.append((candidate, past.get("work_id", f"history-{index}")))
    pairs = [(a, b, "current_batch", None) for a, b in itertools.combinations(candidates, 2)]
    pairs += [(a, b, "supplied_history", work_id) for a in candidates for b, work_id in history_candidates]
    for left, right, scope, work_id in pairs:
        a, b = structure(left), structure(right)
        item = {"left": left["id"], "right": right["id"], "scope": scope, "history_work_id": work_id}
        if a is None or b is None:
            item.update({"status": "insufficient_data", "changed_label_dimensions": None})
        else:
            changed = [key for key in DIMENSIONS if a[key] != b[key]]
            item.update({"changed_label_dimensions": changed,
                         "status": "review_structure_similarity" if len(changed) < minimum else "labels_differ_manual_image_review_required"})
            if len(changed) < minimum:
                findings.append({"code": "structure_repeat_hint", **item})
        comparisons.append(item)
    all_candidates = [(c, Path(base), "current_batch", None) for c in candidates]
    all_candidates += [(c, Path(history_base or base), "supplied_history", w) for c, w in history_candidates]
    features = {}
    pillow_available = True
    try:
        import PIL  # noqa: F401
    except ImportError:
        pillow_available = False
    for index, (candidate, root, scope, work_id) in enumerate(all_candidates):
        raw_path = candidate.get("image_path")
        if not raw_path:
            if scope == "current_batch" and record.get("stage", "plan") == "image":
                findings.append({"code": "image_not_supplied", "candidate": candidate["id"]})
            continue
        if not isinstance(raw_path, str):
            findings.append({"code": "invalid_image_path", "candidate": candidate["id"]})
            continue
        if not pillow_available:
            findings.append({"code": "visual_check_unavailable_pillow_missing", "candidate": candidate["id"]})
            continue
        try:
            features[index] = image_features(root / raw_path)
        except (OSError, ValueError) as exc:
            findings.append({"code": "image_unreadable", "candidate": candidate["id"], "reason": str(exc)})
    for i, j in itertools.combinations(features, 2):
        a, _, a_scope, _ = all_candidates[i]
        b, _, b_scope, b_work = all_candidates[j]
        if a_scope != "current_batch":
            continue
        result = compare_images(features[i], features[j])
        item = {"left": a["id"], "right": b["id"], "scope": b_scope, "history_work_id": b_work, **result}
        image_results.append(item)
        if result["requires_review"]:
            findings.append({"code": result["kind"], **item})
    return {"brand": "初柒 CHU QI", "account": "117148516", "skill_version": "4.3",
            "work_id": record.get("work_id"), "stage": record.get("stage", "plan"),
            "decision": "revise_or_review" if findings else "no_local_flags_manual_review_still_required",
            "history_status": "not_provided" if history is None else ("supplied_empty" if not history["records"] else "supplied_records_only"),
            "history_candidates_compared": len(history_candidates), "local_images_read": len(features),
            "web_reverse_search": "not_run", "copyright_assessment": "not_performed",
            "structure_comparisons": comparisons, "image_comparisons": image_results, "findings": findings,
            "limitations": ["Only supplied records and local images were compared; no internet search or four-platform generation was performed.",
                            "Structural labels are not semantic or visual proof; renamed labels can evade this check.",
                            "Perceptual hashes and alpha IoU have false positives and false negatives; defaults are uncalibrated review thresholds.",
                            "Opaque images have no alpha silhouette analysis; tiny edits, crops and differing poses may evade visual checks.",
                            "No local flags is not an originality, exclusivity or copyright certificate."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        record = json.loads(args.record.read_text(encoding="utf-8-sig"))
        history = json.loads(args.history.read_text(encoding="utf-8-sig")) if args.history else None
        report = evaluate(record, history, args.record.parent, args.history.parent if args.history else None)
        content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(content, encoding="utf-8")
        else:
            print(content)
        return 0  # Findings are review hints, not automated acceptance or rejection.
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(2, f"Input/check error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
