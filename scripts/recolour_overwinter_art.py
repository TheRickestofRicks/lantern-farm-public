#!/usr/bin/env python3
"""Make the Storybook art for the overwintering crops by recolouring existing crop art.

No image model is used and nothing is bought. Kale is spinach turned blue-green,
garlic is a pale onion, winter onion is a greener onion, and wild onion is a green onion
bed. Run from the repo root: python3 scripts/recolour_overwinter_art.py
These are stand-ins; painted art can replace the PNGs later without code changes.

WARNING (2026-12-10): the tile overlays for kale, garlic, winter onion and wild onion are now
real Storybook paintings. Do NOT run this script again without care: it would overwrite them
with recolours.
"""
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / "static" / "packs" / "storybook"


def recolour(src: Path, hue: int = 0, sat: float = 1.0, val: float = 1.0) -> Image.Image:
    im = Image.open(src).convert("RGBA")
    alpha = im.getchannel("A")
    h, s, v = im.convert("RGB").convert("HSV").split()
    h = h.point(lambda x: (x + hue) % 256)
    s = s.point(lambda x: max(0, min(255, int(x * sat))))
    v = v.point(lambda x: max(0, min(255, int(x * val))))
    out = Image.merge("HSV", (h, s, v)).convert("RGB").convert("RGBA")
    out.putalpha(alpha)
    return out


# (new kind, source kind, hue, saturation, value, overlay stages, item art)
KINDS = [
    ("kale", "spinach", 10, 0.85, 0.8,
     {"seed": "seed", "sprouting": "sprouting", "growing": "growing", "mature": "mature",
      "regrowing": "growing", "withered": "withered", "frost_bitten": "frost_bitten"}, True),
    ("garlic", "onion", -3, 0.3, 1.1,
     {"seed": "seed", "sprouting": "sprouting", "growing": "growing", "mature": "mature",
      "withered": "withered", "frost_bitten": "frost_bitten"}, True),
    ("winter_onion", "onion", 10, 0.7, 1.0,
     {"seed": "seed", "sprouting": "sprouting", "growing": "growing", "mature": "mature",
      "withered": "withered", "frost_bitten": "frost_bitten"}, True),
    ("wild_onion", "onion", 14, 0.9, 0.95,
     {"seed": "seed", "sprouting": "sprouting", "growing": "growing", "mature": "mature",
      "regrowing": "growing", "dormant": "seed", "withered": "withered", "frost_bitten": "frost_bitten"},
     False),
]


def main() -> None:
    manifest_path = ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    for kind, base, hue, sat, val, stages, make_item in KINDS:
        for stage, src_stage in stages.items():
            dest_name = f"{kind}_{stage}"
            src = ROOT / "overlays" / f"{base}_{src_stage}.png"
            dest = ROOT / "overlays" / f"{dest_name}.png"
            this_val = val * (0.8 if stage == "dormant" else 1.0)
            recolour(src, hue, sat, this_val).save(dest)
            manifest["overlays"][dest_name] = f"overlays/{dest_name}.png"
        items = {f"{kind}_seed": f"{base}_seed"}
        if make_item:
            items[kind] = base
        for new, old in items.items():
            recolour(ROOT / "items" / f"{old}.png", hue, sat, val).save(ROOT / "items" / f"{new}.png")
            manifest["items"][new] = f"items/{new}.png"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
