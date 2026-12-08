"""HTTP API.

POST /extract   multipart file (PNG, JPEG or a one-page PDF rendered beforehand)
GET  /health
"""

from __future__ import annotations

import io

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from PIL import Image, UnidentifiedImageError

from . import __version__
from .pipeline import process_image

app = FastAPI(title="invoicept", version=__version__)
MAX_BYTES = 15 * 1024 * 1024


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.post("/extract")
async def extract(
    file: UploadFile = File(...),
    repair: bool = Query(True, description="correct values using the invoice's own constraints"),
    qr: bool = Query(True, description="read the fiscal QR code when present"),
) -> dict:
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file too large")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(415, "not an image") from exc
    return process_image(img, use_repair=repair, use_qr=qr).to_dict()
