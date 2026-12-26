"""Generate the original macOS app icon (iClip.icns) for iClip by Isaac.

Domain: Desktop build asset generation (zero third-party icon reuse).
IO: Writes assets/iClip.icns and assets/iClip-512.png using Pillow and macOS iconutil.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
ICNS_PATH = ASSETS_DIR / "iClip.icns"
PREVIEW_PNG = ASSETS_DIR / "iClip-512.png"


def _squircle_mask(size: int, margin: int, power: float = 4.6) -> Image.Image:
    """Render a smooth macOS continuous-curvature squircle alpha mask."""
    mask = Image.new("L", (size, size), 0)
    px = mask.load()
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    radius = (size / 2.0) - margin
    for y in range(size):
        dy = abs((y - cy) / radius)
        if dy > 1.03:
            continue
        dy_p = dy**power
        for x in range(size):
            dx = abs((x - cx) / radius)
            if dx > 1.03:
                continue
            val = (dx**power + dy_p) ** (1.0 / power)
            if val <= 0.992:
                px[x, y] = 255
            elif val < 1.008:
                alpha = int(max(0.0, min(1.0, (1.008 - val) / 0.016)) * 255)
                px[x, y] = alpha
    return mask


def render_master_icon(size: int = 1024) -> Image.Image:
    """Render a 1024x1024 macOS icon for iClip by Isaac."""
    margin = int(size * 0.098)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # 1. Soft drop shadow underneath the squircle
    mask = _squircle_mask(size, margin)
    shadow_layer = Image.new("RGBA", (size, size), (7, 17, 42, 0))
    shadow_layer.paste((7, 17, 42, 115), (0, int(size * 0.022)), mask)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=size * 0.024))
    canvas.alpha_composite(shadow_layer)

    # 2. Deep cobalt-indigo diagonal gradient background inside squircle
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg_px = bg.load()
    span = size - 2 * margin
    for y in range(margin, size - margin):
        ty = (y - margin) / max(span, 1)
        for x in range(margin, size - margin):
            tx = (x - margin) / max(span, 1)
            t = 0.58 * ty + 0.42 * (1.0 - tx)
            # Subtle radial lift near top-left
            dist = math.hypot(tx - 0.24, ty - 0.20)
            glow = max(0.0, 1.0 - dist * 1.45) ** 2 * 0.26
            r = int(min(255, (14 + 34 * (1 - t) + 58 * glow)))
            g = int(min(255, (48 + 94 * (1 - t) + 84 * glow)))
            b = int(min(255, (124 + 122 * (1 - t) + 46 * glow)))
            bg_px[x, y] = (r, g, b, 255)

    # Subtle inner glass rim highlight
    rim_outer = mask
    rim_inner = _squircle_mask(size, margin + int(size * 0.008))
    rim = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    r_px = rim.load()
    mo = rim_outer.load()
    mi = rim_inner.load()
    for y in range(size):
        for x in range(size):
            diff = max(0, mo[x, y] - mi[x, y])
            if diff:
                r_px[x, y] = (210, 232, 255, int(diff * 0.34))

    sq_comp = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sq_comp.paste(bg, (0, 0), mask)
    sq_comp.alpha_composite(rim)
    canvas.alpha_composite(sq_comp)

    # 3. Crisp layered reading card / bookmark silhouette + geometric clip ribbon
    glyph = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glyph)

    # Frosted translucent back card (gives depth & library feel)
    back_card = (int(size * 0.24), int(size * 0.26), int(size * 0.66), int(size * 0.77))
    draw.rounded_rectangle(back_card, radius=int(size * 0.07), fill=(255, 255, 255, 48), outline=(255, 255, 255, 85), width=int(size * 0.008))

    # Crisp primary bookmark ribbon shape on center-left/right
    bx0, by0, bx1, by1 = int(size * 0.32), int(size * 0.23), int(size * 0.71), int(size * 0.79)
    notch_y = int(size * 0.67)
    mid_x = (bx0 + bx1) // 2
    r_top = int(size * 0.068)

    # Draw solid white bookmark body with rounded top corners and V-notch bottom
    bm = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bm_draw = ImageDraw.Draw(bm)
    bm_draw.rounded_rectangle((bx0, by0, bx1, by1), radius=r_top, fill=(255, 255, 255, 248))
    # Carve out bottom V-notch cleanly
    bm_draw.polygon([(bx0 - 2, by1 + 2), (mid_x, notch_y), (bx1 + 2, by1 + 2)], fill=(0, 0, 0, 0))
    # Carve out two subtle ink quote bars inside the bookmark to evoke original-quote recall
    bar_x0 = int(size * 0.40)
    bm_draw.rounded_rectangle((bar_x0, int(size * 0.36), int(size * 0.63), int(size * 0.405)), radius=int(size * 0.02), fill=(22, 82, 201, 225))
    bm_draw.rounded_rectangle((bar_x0, int(size * 0.455), int(size * 0.58), int(size * 0.50)), radius=int(size * 0.02), fill=(22, 82, 201, 165))
    bm_draw.rounded_rectangle((bar_x0, int(size * 0.55), int(size * 0.53), int(size * 0.59)), radius=int(size * 0.018), fill=(22, 82, 201, 115))

    # Soft shadow for bookmark
    bm_shadow = Image.new("RGBA", (size, size), (8, 22, 58, 0))
    bm_shadow.paste((8, 22, 58, 95), (0, int(size * 0.018)), bm.split()[3])
    bm_shadow = bm_shadow.filter(ImageFilter.GaussianBlur(radius=size * 0.018))
    glyph.alpha_composite(bm_shadow)
    glyph.alpha_composite(bm)

    # 4. Warm champagne-gold 4-point insight spark at top-right corner
    sx, sy = int(size * 0.72), int(size * 0.27)
    outer_r = int(size * 0.115)
    inner_r = int(size * 0.032)
    pts = []
    for idx in range(8):
        ang = idx * math.pi / 4.0
        rad = outer_r if idx % 2 == 0 else inner_r
        pts.append((sx + math.cos(ang) * rad, sy + math.sin(ang) * rad))

    spark_glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(spark_glow).polygon(pts, fill=(253, 224, 120, 175))
    spark_glow = spark_glow.filter(ImageFilter.GaussianBlur(radius=size * 0.022))
    glyph.alpha_composite(spark_glow)
    ImageDraw.Draw(glyph).polygon(pts, fill=(255, 244, 198, 255))

    canvas.alpha_composite(glyph)
    return canvas


def build_icns(icns_path: Path = ICNS_PATH, preview_png: Path = PREVIEW_PNG) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    master = render_master_icon(1024)
    master.resize((512, 512), Image.Resampling.LANCZOS).save(preview_png, format="PNG")

    if sys.platform != "darwin" or not shutil.which("iconutil"):
        raise RuntimeError("macOS iconutil is required to build .icns")

    with tempfile.TemporaryDirectory(prefix="iclip_iconset_") as tmp:
        iconset = Path(tmp) / "iClip.iconset"
        iconset.mkdir()
        specs = [
            (16, "icon_16x16.png"),
            (32, "icon_16x16@2x.png"),
            (32, "icon_32x32.png"),
            (64, "icon_32x32@2x.png"),
            (128, "icon_128x128.png"),
            (256, "icon_128x128@2x.png"),
            (256, "icon_256x256.png"),
            (512, "icon_256x256@2x.png"),
            (512, "icon_512x512.png"),
            (1024, "icon_512x512@2x.png"),
        ]
        for px_size, filename in specs:
            img = master if px_size == 1024 else master.resize((px_size, px_size), Image.Resampling.LANCZOS)
            img.save(iconset / filename, format="PNG")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns_path)], check=True)


if __name__ == "__main__":
    build_icns()
    print(f"Generated {ICNS_PATH} ({ICNS_PATH.stat().st_size} bytes) and {PREVIEW_PNG}")
