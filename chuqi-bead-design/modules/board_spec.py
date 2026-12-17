"""Validate the pegboard and artwork canvas chosen before drawing."""
from image_input import open_image


def require_board_lock(spec, cols=None, rows=None):
    if not isinstance(spec, dict):
        raise ValueError("原创需先确认钉板和图案格数，提供规格锁定记录")
    for key in ("cols", "rows", "board_cols", "board_rows"):
        if type(spec.get(key)) is not int or spec[key] < 1:
            raise ValueError("钉板和图案的宽、高格数必须为正整数")
    size = spec.get("bead_mm")
    if type(size) not in (int, float) or not 0 < size < float("inf"):
        raise ValueError("请记录已确认的豆规格，单位为毫米")
    if not isinstance(spec.get("user_message"), str) or not spec["user_message"].strip():
        raise ValueError("缺少用户对钉板和图案格数的确认")
    if (cols is not None and cols != spec["cols"]) or (rows is not None and rows != spec["rows"]):
        raise ValueError(f"图案必须沿用已确认的 {spec['cols']}×{spec['rows']} 格（宽×高）")
    return spec


def check_canvas(source, spec):
    with open_image(source) as image:
        width, height = image.size
    if width * spec["rows"] != height * spec["cols"]:
        raise ValueError("原图画布比例与锁定图案格数不符，请按锁定比例整理原图后让用户确认")
