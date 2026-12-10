#!/usr/bin/env python3
"""Paint the keepsake wall shelf from existing Storybook cabin art (no paid image model).

The shelf board is the wooden top of the pantry cabinet, widened; the keepsakes on it
are the jars and sack from that same cabinet, plus a small painted placard. Run from the
repo root: python3 scripts/make_shelf_art.py
"""
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / "static" / "packs" / "storybook"


def widen(board: Image.Image, left_w: int, right_w: int, middle: tuple[int, int], total: int) -> Image.Image:
    left = board.crop((0, 0, left_w, board.height))
    right = board.crop((board.width - right_w, 0, board.width, board.height))
    mid = board.crop((middle[0], 0, middle[1], board.height))
    out = Image.new("RGBA", (total, board.height), (0, 0, 0, 0))
    out.alpha_composite(left, (0, 0))
    x = left_w
    while x < total - right_w:
        out.alpha_composite(mid, (x, 0))
        x += mid.width
    out.alpha_composite(right, (total - right_w, 0))
    return out


def _plain_run(board: Image.Image) -> tuple[int, int]:
    """Longest stretch of columns with no dark specks in the board's top band."""
    def clean(x: int) -> bool:
        for y in range(0, min(6, board.height)):
            p = board.getpixel((x, y))
            if p[3] > 0 and sum(p[:3]) < 150:
                return False
        return board.getpixel((x, board.height // 2))[3] > 0

    best = (0, 0)
    start = None
    for x in range(board.width + 1):
        ok = x < board.width and clean(x)
        if ok and start is None:
            start = x
        if not ok and start is not None:
            if x - start > best[1] - best[0]:
                best = (start, x)
            start = None
    return best


def clean_board(board: Image.Image, total: int) -> Image.Image:
    a, b = _plain_run(board)
    cap = 22
    left = board.crop((0, 0, cap, board.height))
    right = board.crop((board.width - cap, 0, board.width, board.height))
    seg = board.crop((a + 2, 0, b - 2, board.height))
    flipped = seg.transpose(Image.FLIP_LEFT_RIGHT)
    out = Image.new("RGBA", (total, board.height), (0, 0, 0, 0))
    out.alpha_composite(left, (0, 0))
    x = cap
    use_flip = False
    while x < total - cap:
        piece = flipped if use_flip else seg
        out.alpha_composite(piece, (x, 0))
        x += piece.width
        use_flip = not use_flip
    out.alpha_composite(right, (total - cap, 0))
    return out


def main() -> None:
    src = Image.open(ROOT / "overlays" / "cabin_kitchen_pantry.png").convert("RGBA")
    # The cabinet's top board: cornice, lip and the end caps.
    board = src.crop((174, 31, 337, 45))
    # A seamless shelf: keep both ornate end caps and mirror a clean stretch of the plain
    # middle (found automatically, so the board has no tiled seam).
    shelf = clean_board(board, 330)
    keepsakes = src.crop((200, 2, 272, 32))  # two jam jars and a sack

    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    shelf_x = (512 - shelf.width) // 2
    shelf_y = 112
    canvas.alpha_composite(shelf, (shelf_x, shelf_y))
    # Keepsakes stand on the board (scaled up a little so they read on the tile).
    k = keepsakes.resize((int(keepsakes.width * 1.5), int(keepsakes.height * 1.5)), Image.LANCZOS)
    canvas.alpha_composite(k, (shelf_x + 40, shelf_y - k.height + 4))
    # A small cream placard leaning on the board.
    placard = Image.new("RGBA", (46, 30), (0, 0, 0, 0))
    from PIL import ImageDraw
    d = ImageDraw.Draw(placard)
    d.rounded_rectangle((1, 1, 44, 28), radius=3, fill=(238, 222, 184, 255), outline=(120, 84, 46, 255), width=2)
    d.line((9, 10, 37, 10), fill=(150, 110, 70, 255), width=2)
    d.line((9, 17, 32, 17), fill=(150, 110, 70, 255), width=2)
    canvas.alpha_composite(placard, (shelf_x + shelf.width - 100, shelf_y - 24))
    canvas.save(ROOT / "overlays" / "cabin_shelf.png")

    manifest_path = ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["overlays"]["cabin_shelf"] = "overlays/cabin_shelf.png"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
