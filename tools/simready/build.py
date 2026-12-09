"""Fetch the SimReady assets used by the 3D room and convert them to web GLBs.

    make room-assets        # -> web/public/models/*.glb + web/public/models/CREDITS.md

Source: huggingface.co/datasets/nvidia/simready-assets (CC BY 4.0, attribution required:
CREDITS.md is generated next to the models and linked from the /room/ page). Downloads go to
a cache folder outside the repo (only the converted GLBs are committed).
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path

from usd2glb import convert

DATASET = "nvidia/simready-assets"
BASE = f"https://huggingface.co/datasets/{DATASET}"

# out name: (SimReady asset, max triangles, loose borders)
ASSETS: dict[str, tuple[str, int, bool]] = {
    "desk": ("desk_a01", 30_000, True),
    "chair": ("chair_office_amf_black_a01", 25_000, False),
    "monitor": ("computer_monitor_office_a01", 12_000, False),
    "keyboard": ("computer_keyboard_a01", 8_000, True),
    "mouse": ("computer_mouse_office_b01", 6_000, True),
    "glass": ("dishware_glass_tumbler_a01", 6_000, False),
    "mug": ("dishware_mug_a01", 6_000, False),
    "clock": ("decor_wallClock_a01", 10_000, False),
    "orchid": ("decor_plant_pottedOrchid_a01", 30_000, True),
}


def fetch(asset: str, cache: Path) -> Path:
    """Download one asset folder (thumbnails skipped); files already present are kept."""
    url = f"https://huggingface.co/api/datasets/{DATASET}/tree/main/{asset}?recursive=true"
    with urllib.request.urlopen(url, timeout=60) as r:
        items = json.load(r)
    for item in items:
        path = item["path"]
        if item["type"] != "file" or "/.thumbs/" in path:
            continue
        dest = cache / path
        if dest.exists() and dest.stat().st_size == item["size"]:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"{BASE}/resolve/main/{path}", dest)
    roots = sorted((cache / asset / "simready_usd").glob("sm_*.usd*"))
    if not roots:
        raise SystemExit(f"{asset}: no root USD found")
    return roots[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", type=Path, default=Path(os.environ.get("SIMREADY_CACHE", ".cache")))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tex-size", type=int, default=512)
    ap.add_argument("only", nargs="*", help="subset of output names")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    for name, (asset, max_tris, loose) in ASSETS.items():
        if args.only and name not in args.only:
            continue
        root = fetch(asset, args.cache)
        convert(str(root), str(args.out / f"{name}.glb"), args.tex_size, max_tris, not loose)

    lines = [
        "# 3D model credits",
        "",
        f"Converted from [NVIDIA SimReady assets]({BASE}) (OpenUSD -> glTF, decimated, textures",
        "downscaled) by `tools/simready/build.py`. Licensed under",
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). © NVIDIA Corporation.",
        "",
        "| File | SimReady asset |",
        "|---|---|",
        *(f"| `{n}.glb` | [{a}]({BASE}/tree/main/{a}) |" for n, (a, _, _) in ASSETS.items()),
        "",
    ]
    (args.out / "CREDITS.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
