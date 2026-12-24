#!/usr/bin/env python3
# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Brand PNGs from the maintainer's logo (a JPEG on white).

    python scripts/build_brand.py images/brand/logo-source.jpg custom_components/utility_history_assistant/brand

The white background goes transparent: on the badge's side only the white joined to the image's edge (so the
databases inside the badge stay), on the text's side all of it (the letters' holes too). The soft shadow under the
badge is dropped. The badge alone is the icon; dark_logo has the text lightened for dark themes. Needs Pillow,
numpy and scipy (not runtime requirements). Also `readme-banner.jpg` (in the source's folder): the logo on its white
background at 1800 x 756 (the same as Utility Tariff Assistant's and Utility Bill Assistant's), for the README.
Adapted from Utility Bill Assistant's script of the same name.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

SPLIT = 937  # x between the badge and the text, in the 2576 px wide source
SHADOW_FROM = 1085  # y from which the shadow shows beside the badge's bottom tip
BANNER_SIZE = (1800, 756)
BANNER_MARGIN = 48  # source pixels of white kept each side of the logo


def _transparent(path: Path) -> np.ndarray:
    src = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    lightest = src.min(axis=2)
    text_alpha = np.clip((225 - lightest) / 150, 0, 1)  # from 225: leaves out the JPEG's faint halo
    badge_alpha = np.clip((190 - lightest) / 80, 0, 1)
    near_white = lightest >= 200
    near_white[:, SPLIT:] = True
    labels, _ = ndimage.label(near_white)
    edge = set(np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])) - {0}
    # The background, plus a few pixels into the badge's rim so its edge fades smoothly
    outside = ndimage.binary_dilation(np.isin(labels, list(edge)), iterations=4)
    alpha = np.where(outside, badge_alpha, 1.0)
    # Round the bottom tip, the shadow is a light grey; the badge's rim is strongly blue or dark
    colour = src.max(axis=2) - lightest
    badge = np.maximum((colour - 80) / 60, (110 - src.max(axis=2)) / 20)
    alpha[SHADOW_FROM:, :] *= np.clip(badge[SHADOW_FROM:, :], 0, 1)
    alpha[:, SPLIT:] = text_alpha[:, SPLIT:]
    a = np.maximum(alpha, 1e-3)[..., None]
    rgb = np.clip((src - 255 * (1 - a)) / a, 0, 255)  # un-blend from white
    return np.dstack([rgb, alpha * 255]).astype(np.uint8)


def _trim(image: Image.Image) -> Image.Image:
    return image.crop(image.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox())


def _height(image: Image.Image, height: int) -> Image.Image:
    return image.resize((round(image.width * height / image.height), height), Image.LANCZOS)


def _square(image: Image.Image, size: int) -> Image.Image:
    side = max(image.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas.resize((size, size), Image.LANCZOS)


def _banner(path: Path) -> None:
    image = Image.open(path).convert("RGB")
    ink = np.asarray(image).min(axis=2) < 225
    ys, xs = np.where(ink)
    width = int(xs.max() - xs.min()) + 1 + 2 * BANNER_MARGIN
    height = round(width * BANNER_SIZE[1] / BANNER_SIZE[0])
    left, top = int(xs.min()) - BANNER_MARGIN, int(ys.min() + ys.max() + 1 - height) // 2
    if left < 0 or top < 0 or left + width > image.width or top + height > image.height:
        raise SystemExit("The logo is too close to the image's edge for the banner's margins.")
    banner = image.crop((left, top, left + width, top + height)).resize(BANNER_SIZE, Image.LANCZOS)
    banner.save(path.parent / "readme-banner.jpg", quality=92)


def main(source: str, out: str) -> None:
    _banner(Path(source))
    rgba = _transparent(Path(source))
    full = Image.fromarray(rgba, "RGBA")
    logo = _trim(full)
    badge = _trim(full.crop((0, 0, SPLIT, full.height)))
    dark = rgba.copy()
    dark[:, SPLIT:, :3] = (236, 241, 248)
    dark_logo = _trim(Image.fromarray(dark, "RGBA"))
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    for name, image in {
        "icon.png": _square(badge, 256),
        "icon@2x.png": _square(badge, 512),
        "logo.png": _height(logo, 128),
        "logo@2x.png": _height(logo, 256),
        "dark_logo.png": _height(dark_logo, 128),
        "dark_logo@2x.png": _height(dark_logo, 256),
    }.items():
        image.save(folder / name)


if __name__ == "__main__":
    main(*sys.argv[1:3])
