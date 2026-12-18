"""Preserve observed source hairlines at the requested grid without inventing pixels."""
from collections import Counter, defaultdict

from PIL import Image

from uniform_source import uniform_source_masks


def thin_centerline(points):
    """Topology-preserving two-pass thinning of a binary ink component."""
    remaining = set(points)
    while remaining:
        changed = False
        for first_pass in (True, False):
            remove = set()
            for x, y in remaining:
                adjacent = tuple(point in remaining for point in (
                    (x,y-1),(x+1,y-1),(x+1,y),(x+1,y+1),
                    (x,y+1),(x-1,y+1),(x-1,y),(x-1,y-1)))
                count = sum(adjacent)
                if not 2 <= count <= 6:
                    continue
                transitions = sum(not adjacent[i] and adjacent[(i+1)%8] for i in range(8))
                if transitions != 1:
                    continue
                north, _, east, _, south, _, west, _ = adjacent
                protected = (north and east and south or east and south and west) if first_pass else (
                    north and east and west or north and south and west)
                if not protected:
                    remove.add((x,y))
            remaining.difference_update(remove)
            changed |= bool(remove)
        if not changed:
            break
    return remaining


def project_strokes(source, empty, palette, matrix, policy, fit):
    """Project only specifically selected source ink, retaining the majority-color fills."""
    cols, rows = len(matrix[0]), len(matrix)
    scale = min(cols/source.width, rows/source.height)
    width, height = (cols,rows) if fit == "stretch" else (
        max(1,round(source.width*scale)), max(1,round(source.height*scale)))
    left, top = (cols-width)//2, (rows-height)//2
    refs = {color["code"]: color for color in palette}
    proposals = defaultdict(Counter)
    protected_grid = None

    def grid_position(x, y):
        return (top + (2*y+1)*height//(2*source.height),
                left + (2*x+1)*width//(2*source.width))

    for code, box, mask, protected in uniform_source_masks(source, empty, palette, policy, diagonal=True):
        if protected_grid is None:
            protected_grid = Image.new("L",(cols,rows))
            protected_grid.paste(protected.resize((width,height),Image.Resampling.BOX),(left,top))
        pixels = mask.load()
        points = {(x,y) for y in range(mask.height) for x in range(mask.width) if pixels[x,y]}
        coverage = Counter(grid_position(x+box[0], y+box[1]) for x,y in points)
        # Reserve already-correct cells as well, so another feature cannot overwrite them.
        if all(matrix[y][x]["code"] == code for y,x in coverage):
            projected = set(coverage)
        else:
            centerline = thin_centerline(points)
            projected = {grid_position(x+box[0], y+box[1]) for x,y in centerline}
        if not projected and coverage:
            projected.add(min(coverage, key=lambda position: (-coverage[position],position)))
        for y,x in projected:
            proposals[y,x][code] = max(proposals[y,x][code],coverage[y,x])

    for (y,x), choices in sorted(proposals.items()):
        cell = matrix[y][x]
        if len(choices) != 1:
            cell["stroke_conflict"] = sorted(choices)
            continue
        code, support = next(iter(choices.items()))
        if (protected_grid.getpixel((x,y)) > 0 and cell["code"] != code or
                cell.get("uniform_required_code",code) != code):
            cell["stroke_conflict"] = [cell["code"],code]
            continue
        if cell["code"] != code:
            cell["stroke_previous_code"] = cell["code"]
            cell.update(code=code, matched_hex=refs[code]["hex"], validation=refs[code]["validation"])
        cell.update(stroke_required_code=code, stroke_source_pixels=support)
    return matrix


def stroke_summary(matrix):
    return {
        "restored_cells": sum("stroke_previous_code" in cell for row in matrix for cell in row),
        "supported_cells": sum("stroke_required_code" in cell for row in matrix for cell in row),
        "conflicts": [
            {"row":cell["row"], "col":cell["col"], "codes":cell["stroke_conflict"]}
            for row in matrix for cell in row if "stroke_conflict" in cell
        ],
    }
