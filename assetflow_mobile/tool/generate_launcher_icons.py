#!/usr/bin/env python3
"""Generate the Android launcher icons from the official BW Familly logo.

Why this exists: shipped as a single "legacy" icon, the logo (a blue
rounded tile with the emblem) is placed by modern launchers - Samsung One
UI in particular - inside a white container. An adaptive icon whose layers
are the logo's own blue tile leaves the launcher nothing to fill with white.

Layers (108 dp canvas, launchers show roughly the middle 72 dp):
  background  the tile's own edge colours continued outward, so the
              corners of square-ish masks stay blue, never white
  foreground  the unmodified logo tile, scaled so it fills a 72 dp circle
              while the emblem stays inside the visible area
  monochrome  the emblem only, for Android 13+ themed icons
Legacy PNGs (API < 26) are the transparent tile itself.

Usage:  python3 tool/generate_launcher_icons.py   (needs Pillow + numpy)
"""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "tool" / "brand" / "bw_logo_source.png"
RES = ROOT / "android" / "app" / "src" / "main" / "res"
DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}

# Measured on the 1254 px source: tile bounds, the radius inside which
# the tile is fully opaque, and the farthest emblem pixel from the centre.
TILE_BOX = (97, 113, 1158, 1152)
OPAQUE_RADIUS_PX = 515
VISIBLE_RADIUS_DP = 36.0


def emblem_mask(rgba: np.ndarray) -> np.ndarray:
    """White/gold emblem pixels (the tile itself is blue: red channel low)."""
    r, a = rgba[..., 0].astype(float), rgba[..., 3].astype(float)
    return (a > 200) & (r > 110)


def render_background(rgba: np.ndarray, size_px: int, tile_scale_dp: float) -> Image.Image:
    """Continue the tile's own edge colour outward along rays from its
    centre, so square-ish launcher masks show no seam at the tile corners."""
    x0, y0, x1, y1 = TILE_BOX
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    n_angles = 1440
    angles = np.arange(n_angles) * 2 * np.pi / n_angles
    edge_rgb = np.zeros((n_angles, 3))
    edge_r = np.zeros(n_angles)
    opaque = rgba[..., 3] >= 250
    for i, t in enumerate(angles):
        r = 0.0
        while True:
            x, y = int(cx + (r + 1) * np.cos(t)), int(cy + (r + 1) * np.sin(t))
            if not (0 <= x < rgba.shape[1] and 0 <= y < rgba.shape[0]) or not opaque[y, x]:
                break
            r += 1
        edge_r[i] = r
        # average a short run just inside the rim
        pts = [(int(cx + q * np.cos(t)), int(cy + q * np.sin(t))) for q in np.arange(max(r - 14, 0), max(r - 4, 1))]
        edge_rgb[i] = np.mean([rgba[y, x, :3] for x, y in pts], axis=0)
    # light smoothing around the circle to avoid streaks
    k = 9
    pad = np.concatenate([edge_rgb[-k:], edge_rgb, edge_rgb[:k]])
    edge_rgb = np.array([pad[i:i + 2 * k + 1].mean(0) for i in range(n_angles)])

    dp = size_px / 108.0
    yy, xx = np.mgrid[0:size_px, 0:size_px]
    lx = (xx - size_px / 2) / dp / tile_scale_dp + cx
    ly = (yy - size_px / 2) / dp / tile_scale_dp + cy
    idx = ((np.arctan2(ly - cy, lx - cx) % (2 * np.pi)) / (2 * np.pi) * n_angles).astype(int) % n_angles
    rgb = edge_rgb[idx]
    inside = np.hypot(lx - cx, ly - cy) < edge_r[idx] - 4
    lxi, lyi = np.clip(lx.astype(int), 0, rgba.shape[1] - 1), np.clip(ly.astype(int), 0, rgba.shape[0] - 1)
    rgb[inside] = rgba[lyi[inside], lxi[inside], :3]
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def render_layer(src: Image.Image, size_px: int, tile_scale_dp: float) -> Image.Image:
    """Place the source (logo coordinates) on a 108 dp canvas."""
    x0, y0, x1, y1 = TILE_BOX
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    dp = size_px / 108.0
    scale = dp * tile_scale_dp  # canvas px per logo px
    w, h = src.size
    big = src.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    canvas.alpha_composite(big, (round(size_px / 2 - cx * scale), round(size_px / 2 - cy * scale)))
    return canvas


def main() -> None:
    logo = Image.open(LOGO).convert("RGBA")
    rgba = np.asarray(logo)
    # dp per logo px: the fully opaque part of the tile reaches the 36 dp edge
    tile_scale_dp = VISIBLE_RADIUS_DP / OPAQUE_RADIUS_PX

    mono = np.zeros_like(rgba)
    lum = rgba[..., :3].astype(float).mean(-1)
    alpha = np.clip((rgba[..., 0].astype(float) - 60) / 120, 0, 1) * (rgba[..., 3] / 255.0)
    mono[..., :3] = 255
    mono[..., 3] = (alpha * np.clip(lum / 255 * 1.4, 0, 1) * 255).astype(np.uint8)
    mono_img = Image.fromarray(mono, "RGBA")

    tile = logo.crop(TILE_BOX)
    for name, mult in DENSITIES.items():
        d = RES / f"mipmap-{name}"
        d.mkdir(parents=True, exist_ok=True)
        adaptive = round(108 * mult)
        render_background(rgba, adaptive, tile_scale_dp).save(d / "ic_launcher_background.png", optimize=True)
        render_layer(logo, adaptive, tile_scale_dp).save(d / "ic_launcher_foreground.png", optimize=True)
        render_layer(mono_img, adaptive, tile_scale_dp).save(d / "ic_launcher_monochrome.png", optimize=True)
        legacy = round(48 * mult)
        tile.resize((legacy, legacy), Image.LANCZOS).save(d / "ic_launcher.png", optimize=True)

    anydpi = RES / "mipmap-anydpi-v26"
    anydpi.mkdir(exist_ok=True)
    (anydpi / "ic_launcher.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!-- Generated by tool/generate_launcher_icons.py -->\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@mipmap/ic_launcher_background"/>\n'
        '    <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n'
        '    <monochrome android:drawable="@mipmap/ic_launcher_monochrome"/>\n'
        '</adaptive-icon>\n'
    )
    print("Launcher icons written to", RES)


if __name__ == "__main__":
    main()
