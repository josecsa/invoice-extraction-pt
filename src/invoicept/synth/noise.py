"""Scanner and phone-camera degradation.

Each level is a distribution, not a fixed transform, so a seed reproduces the
same page while a dataset still covers a range of conditions.
"""

from __future__ import annotations

import io
import random

import numpy as np
from PIL import Image, ImageFilter

NOISE_LEVELS = ("clean", "light", "heavy")


def _jpeg(img: Image.Image, quality: int) -> Image.Image:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    buf.seek(0)
    return Image.open(buf).convert("L")


def degrade(img: Image.Image, level: str, rng: random.Random) -> Image.Image:
    if level == "clean":
        return img
    if level not in NOISE_LEVELS:
        raise ValueError(f"unknown noise level {level!r}")
    heavy = level == "heavy"

    angle = rng.uniform(-3.0, 3.0) if heavy else rng.uniform(-1.0, 1.0)
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)

    if heavy:  # low-resolution capture, upsampled again
        w, h = img.size
        scale = rng.uniform(0.6, 0.75)
        img = img.resize((int(w * scale), int(h * scale)), Image.BILINEAR).resize(
            (w, h), Image.BILINEAR
        )
    img = img.filter(
        ImageFilter.GaussianBlur(rng.uniform(0.8, 1.3) if heavy else rng.uniform(0.3, 0.7))
    )

    arr = np.asarray(img, dtype=np.float32)
    h, w = arr.shape
    nrng = np.random.default_rng(rng.randrange(2**32))
    # paper tone and uneven lighting
    paper = rng.uniform(225, 250) if heavy else rng.uniform(238, 252)
    arr = arr / 255.0 * paper
    if heavy:
        gx = np.linspace(rng.uniform(-35, 0), rng.uniform(0, 35), w)
        gy = np.linspace(rng.uniform(-25, 0), rng.uniform(0, 25), h)
        arr = arr + gx[None, :] + gy[:, None]
    arr = arr + nrng.normal(0, 10 if heavy else 4, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    return _jpeg(img, rng.randint(30, 50) if heavy else rng.randint(60, 85))
