"""Locate hard-to-place color patches without editing the bead matrix."""
from collections import Counter


def review_colors(matrix):
    rows, cols = len(matrix), len(matrix[0])
    grid = [[cell["code"] for cell in row] for row in matrix]
    beads = {(y, x): code for y, row in enumerate(grid, 1)
             for x, code in enumerate(row, 1) if code != "EMPTY"}
    counts = Counter(beads.values())
    transitions = sum(
        other in beads and beads[other] != code
        for (y, x), code in beads.items()
        for other in ((y + 1, x), (y, x + 1))
    )

    visited = set()
    regions = Counter()
    small_patches = []
    for root, code in beads.items():
        if root in visited:
            continue
        pending, patch = [root], []
        nearby = Counter()
        visited.add(root)
        while pending:
            y, x = pending.pop()
            patch.append((y, x))
            for other in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                other_code = beads.get(other)
                if other_code == code:
                    if other not in visited:
                        pending.append(other)
                        visited.add(other)
                elif other_code is not None:
                    nearby[other_code] += 1
        regions[code] += 1
        if len(patch) <= 2:
            small_patches.append({
                "code": code, "cells": sorted(patch),
                "neighbor_contacts": dict(sorted(nearby.items())),
                "surrounded_by_one_color": len(nearby) == 1 and sum(nearby.values()) == 2 * len(patch) + 2,
            })

    return {
        "rows": rows, "cols": cols, "beads": len(beads),
        "colors": len(counts),
        "different_color_neighbors": transitions,
        "small_patches": small_patches,
        "by_color": [
            {"code": code, "beads": counts[code], "patches": regions[code]}
            for code in sorted(counts, key=lambda code: (-counts[code], code))
        ],
    }


def compare_colors(matrix, baseline, report):
    if (len(matrix), len(matrix[0])) != (len(baseline), len(baseline[0])):
        raise ValueError("换色前后比较需要同一格数，尺寸方案请分别审阅")
    compared = review_colors(baseline)
    changed, occupied_changed = 0, 0
    for new_row, old_row in zip(matrix, baseline):
        for new, old in zip(new_row, old_row):
            new_code, old_code = new["code"], old["code"]
            changed += new_code != old_code
            occupied_changed += (new_code == "EMPTY") != (old_code == "EMPTY")
    return {
        "changed_cells": changed, "changed_empty_or_bead_cells": occupied_changed,
        "colors_before": compared["colors"], "colors_after": report["colors"],
        "different_color_neighbors_before": compared["different_color_neighbors"],
        "different_color_neighbors_after": report["different_color_neighbors"],
        "small_patches_before": len(compared["small_patches"]),
        "small_patches_after": len(report["small_patches"]),
    }
