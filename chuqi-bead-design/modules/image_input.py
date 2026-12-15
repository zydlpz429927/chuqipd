"""Read an image from a file or the exact bytes supplied by the calling platform."""
import hashlib
from io import BytesIO
from pathlib import Path
import sys

from PIL import Image


def image_argument(value):
    """The CLI uses '-' for raw image bytes on stdin."""
    if value != "-":
        return value
    content = sys.stdin.buffer.read()
    if not content:
        raise ValueError("没有收到附件的图片数据")
    return content


def open_image(source):
    return Image.open(BytesIO(source) if isinstance(source, bytes) else source)


def sha256_input(source):
    content = source if isinstance(source, bytes) else Path(source).read_bytes()
    return hashlib.sha256(content).hexdigest()
