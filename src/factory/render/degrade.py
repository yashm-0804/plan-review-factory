"""The scanned look: a clean sheet made to look like a photocopy, the same way every time.

What this does: applies a small tilt (1 degree or less), slight blur, slight contrast loss and Gaussian noise, all from one seed.
What it reads: a PNG path or a Pillow image of 1344x896.
What it writes: an in-memory RGB image of the same size; save_degraded writes a PNG with no metadata.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SIZE = (1344, 896)
BLUR_PX = (0.6, 1.0)  # radius at strength 0 to 1 (strength 0 returns the input unchanged)
NOISE_SIGMA = (4.0, 8.0)  # grey levels
MAX_TILT_DEG = 1.0
CONTRAST_LOSS = 0.12  # at strength 1


def degrade(src: str | Path | Image.Image, seed: int, strength: float = 1.0) -> Image.Image:
    """Return a scanned-looking copy. strength 0 changes nothing; 1 is the full effect. Same seed, same pixels."""
    if not 0.0 <= strength <= 1.0:
        raise ValueError("strength must be between 0 and 1")
    img = (Image.open(src) if isinstance(src, (str, Path)) else src).convert("RGB")
    if img.size != SIZE:
        raise ValueError(f"expected a {SIZE[0]}x{SIZE[1]} sheet, got {img.size[0]}x{img.size[1]}")
    if strength == 0.0:
        return img.copy()
    rng = np.random.default_rng([int(seed) & 0xFFFFFFFF, 5150])  # fixed stream per seed
    tilt = float(rng.uniform(0.5, 1.0)) * MAX_TILT_DEG * strength * (1 if rng.random() < 0.5 else -1)
    noise = rng.normal(0.0, 1.0, (SIZE[1], SIZE[0], 1))  # one value per pixel, same on all channels: grey grain
    img = img.rotate(tilt, resample=Image.Resampling.BICUBIC, center=(SIZE[0] / 2, SIZE[1] / 2), fillcolor=(255, 255, 255))
    radius = BLUR_PX[0] + (BLUR_PX[1] - BLUR_PX[0]) * strength
    img = img.filter(ImageFilter.GaussianBlur(radius))
    a = np.asarray(img, dtype=np.float64)
    a = 255.0 - (255.0 - a) * (1.0 - CONTRAST_LOSS * strength)  # black becomes dark grey, white stays white
    a = a + noise * (NOISE_SIGMA[0] + (NOISE_SIGMA[1] - NOISE_SIGMA[0]) * strength)
    return Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8), "RGB")


def save_degraded(src: str | Path | Image.Image, dst: str | Path, seed: int, strength: float = 1.0) -> None:
    """Write the degraded sheet as a PNG with no metadata."""
    degrade(src, seed, strength).save(dst, format="PNG")
