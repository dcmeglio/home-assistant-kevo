"""Original smart-deadbolt icon: round metal face, glowing blue ring, keyhole.

No third-party names, logos or wordmarks.
Usage: make_lock_icon.py OUT_DIR
"""

import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

S = 2048  # supersampled canvas
C = S / 2


def radial(r_in: float, c_in, c_out, offset=(-0.18, -0.22)) -> Image.Image:
    """Radial gradient (light source top-left) as an RGBA image of size S."""
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    cx, cy = C + offset[0] * S, C + offset[1] * S
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / (r_in * 2.0)
    t = np.clip(d, 0, 1)[..., None]
    c0, c1 = np.array(c_in, np.float32), np.array(c_out, np.float32)
    rgb = c0 * (1 - t) + c1 * t
    a = np.full((S, S, 1), 255, np.float32)
    return Image.fromarray(np.concatenate([rgb, a], -1).astype(np.uint8), "RGBA")


def disc_mask(r: float) -> Image.Image:
    """Return a filled circle mask of radius r."""
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).ellipse((C - r, C - r, C + r, C + r), fill=255)
    return m


def ring_mask(r_out: float, r_in: float) -> Image.Image:
    """Return an annulus mask."""
    m = disc_mask(r_out)
    ImageDraw.Draw(m).ellipse((C - r_in, C - r_in, C + r_in, C + r_in), fill=0)
    return m


def build() -> Image.Image:
    """Draw the icon at the supersampled size."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Outer escutcheon: brushed-metal disc with a darker rim for contrast on
    # light backgrounds.
    r = S * 0.48
    rim = Image.new("RGBA", (S, S), (92, 99, 106, 255))
    img.paste(rim, (0, 0), disc_mask(r))
    body = radial(r, (238, 240, 242), (150, 157, 163))
    img.paste(body, (0, 0), disc_mask(r - S * 0.012))

    # Glowing blue ring: soft outer glow, then a bright crisp band.
    r_out, r_in = S * 0.365, S * 0.315
    glow = Image.new("RGBA", (S, S), (40, 110, 255, 0))
    glow_alpha = ring_mask(r_out + S * 0.02, r_in - S * 0.02).filter(
        ImageFilter.GaussianBlur(S * 0.03)
    )
    glow.putalpha(glow_alpha.point(lambda v: int(v * 0.85)))
    img.alpha_composite(glow)
    band = radial(r_out, (150, 200, 255), (30, 95, 240), offset=(-0.08, -0.1))
    img.paste(band, (0, 0), ring_mask(r_out, r_in))
    core = Image.new("RGBA", (S, S), (215, 235, 255, 255))
    img.paste(
        core,
        (0, 0),
        ring_mask(r_in + S * 0.018, r_in + S * 0.008).filter(
            ImageFilter.GaussianBlur(S * 0.004)
        ),
    )

    # Inner face.
    face = radial(r_in, (246, 247, 248), (176, 182, 188), offset=(-0.12, -0.15))
    img.paste(face, (0, 0), disc_mask(r_in - S * 0.004))

    # Key cylinder: slightly recessed disc with a shadow.
    kr = S * 0.13
    shadow = Image.new("RGBA", (S, S), (60, 66, 72, 0))
    sm = disc_mask(kr + S * 0.012).filter(ImageFilter.GaussianBlur(S * 0.012))
    shadow.putalpha(sm.point(lambda v: int(v * 0.55)))
    img.alpha_composite(shadow, (int(S * 0.006), int(S * 0.012)))
    cyl = radial(kr, (212, 216, 220), (150, 156, 162), offset=(0.05, 0.06))
    img.paste(cyl, (0, 0), disc_mask(kr))

    # Keyway: a simple stepped vertical slot.
    d = ImageDraw.Draw(img)
    slot = (52, 57, 62, 255)
    w = S * 0.034
    top, bottom = C - S * 0.085, C + S * 0.085
    d.rounded_rectangle((C - w / 2, top, C + w / 2, bottom), radius=w * 0.3, fill=slot)
    d.rectangle(
        (C - w / 2 - S * 0.022, C - S * 0.01, C - w / 2, C + S * 0.025), fill=slot
    )
    d.rectangle(
        (C + w / 2, C + S * 0.035, C + w / 2 + S * 0.018, C + S * 0.065), fill=slot
    )
    d.rectangle((C - w / 2 - S * 0.016, top, C - w / 2, top + S * 0.03), fill=slot)
    return img


def export(img: Image.Image, size: int) -> Image.Image:
    """Downscale, trim and centre on a square transparent canvas."""
    small = img.resize((size, size), Image.LANCZOS)
    small = small.crop(small.getbbox())
    scale = size / max(small.size)
    small = small.resize(
        (round(small.width * scale), round(small.height * scale)), Image.LANCZOS
    )
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    # Plain paste: masking with the image itself would apply its alpha twice.
    out.paste(small, ((size - small.width) // 2, (size - small.height) // 2))
    return out


if __name__ == "__main__":
    dest = sys.argv[1]
    art = build()
    export(art, 256).save(f"{dest}/icon.png", optimize=True)
    export(art, 512).save(f"{dest}/icon@2x.png", optimize=True)
