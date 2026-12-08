"""OCR front end: clean up the page, run Tesseract, rebuild text lines.

Tesseract's own block segmentation is unreliable on invoices (two-column headers,
right-aligned amounts), so only its words and boxes are used and the lines are
rebuilt from geometry. Each line is also split into *segments* wherever there is
a wide horizontal gap, which keeps "Total IVA ... 229,91" together while keeping
a VAT summary on the left apart from the totals on the right.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import cv2
import numpy as np
import pytesseract
from PIL import Image

# Tesseract's OpenMP threads fight each other when pages are processed in parallel
# (a 0.3 s page can take a minute). One thread per process, parallelism across pages.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


@dataclass
class Word:
    text: str
    x0: int
    y0: int
    x1: int
    y1: int
    conf: float

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Line:
    words: list[Word]
    groups: list[list[Word]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def segments(self) -> list[str]:
        return [" ".join(w.text for w in g) for g in self.groups] or [self.text]

    @property
    def y(self) -> float:
        return sum(w.cy for w in self.words) / len(self.words)


def estimate_skew(gray: np.ndarray, max_angle: float = 5.0, step: float = 0.1) -> float:
    """Angle (degrees) that makes text rows horizontal, by maximising row-profile variance."""
    small = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    ink = (cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1] > 0).astype(
        np.float32
    )
    h, w = ink.shape
    centre = (w / 2, h / 2)
    best, best_score = 0.0, -1.0
    for angle in np.arange(-max_angle, max_angle + step / 2, step):
        m = cv2.getRotationMatrix2D(centre, float(angle), 1.0)
        rotated = cv2.warpAffine(ink, m, (w, h), flags=cv2.INTER_NEAREST)
        score = float(np.var(rotated.sum(axis=1)))
        if score > best_score:
            best, best_score = float(angle), score
    return best


def blank_dense_regions(gray: np.ndarray, min_size: int = 90) -> np.ndarray:
    """White out large, square, ink-dense blobs (QR codes, logos, stamps).

    Text covers roughly 10-20% of its bounding area, a QR code about half. Left in
    place, an unreadable QR code makes Tesseract's layout analysis drop nearby text
    blocks.
    """
    ink = (cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1] > 0).astype(
        np.float32
    )
    density = cv2.boxFilter(ink, -1, (31, 31))
    dense = (density > 0.38).astype(np.uint8)
    dense = cv2.morphologyEx(dense, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(dense)
    out = gray.copy()
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        if w >= min_size and h >= min_size and 0.7 < w / h < 1.4:
            out[max(y - 20, 0) : y + h + 20, max(x - 20, 0) : x + w + 20] = 255
    return out


def preprocess(img: Image.Image) -> np.ndarray:
    gray = np.asarray(img.convert("L"))
    angle = estimate_skew(gray)
    if abs(angle) > 0.05:
        h, w = gray.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        gray = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    # flatten uneven lighting: divide by a heavily blurred background estimate
    background = cv2.medianBlur(gray, 41)
    flat = cv2.divide(gray, background, scale=255)
    clean = cv2.fastNlMeansDenoising(flat, None, h=12, templateWindowSize=7, searchWindowSize=21)
    return blank_dense_regions(clean)


def ocr_words(gray: np.ndarray, lang: str = "por") -> list[Word]:
    data = pytesseract.image_to_data(
        gray, lang=lang, config="--psm 3", output_type=pytesseract.Output.DICT
    )
    words = []
    for i, text in enumerate(data["text"]):
        text = text.strip()
        if not text or float(data["conf"][i]) < 0:
            continue
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        words.append(Word(text, x, y, x + w, y + h, float(data["conf"][i])))
    return words


def group_lines(words: list[Word]) -> list[Line]:
    if not words:
        return []
    heights = sorted(w.y1 - w.y0 for w in words)
    tol = max(6.0, heights[len(heights) // 2] * 0.55)
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: w.cy):
        if lines and abs(word.cy - np.mean([w.cy for w in lines[-1]])) <= tol:
            lines[-1].append(word)
        else:
            lines.append([word])
    out = []
    for ws in lines:
        ws.sort(key=lambda w: w.x0)
        char_w = np.median([(w.x1 - w.x0) / max(len(w.text), 1) for w in ws])
        groups, current = [], [ws[0]]
        for prev, nxt in zip(ws, ws[1:]):
            if nxt.x0 - prev.x1 > 3.5 * char_w:
                groups.append(current)
                current = []
            current.append(nxt)
        groups.append(current)
        out.append(Line(ws, groups))
    return out


CODE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/"


@dataclass
class Page:
    lines: list[Line]
    gray: np.ndarray | None = None

    def reread(self, words: list[Word], whitelist: str = CODE_CHARS) -> str | None:
        """OCR a few words again as a code: one line, no dictionary, restricted alphabet.

        The language model that helps with Portuguese words hurts on random codes
        such as ATCUD ("PBPR05KB" read as "PBPROSKB").
        """
        if self.gray is None or not words:
            return None
        pad = 6
        h, w = self.gray.shape
        x0, y0 = max(min(x.x0 for x in words) - pad, 0), max(min(x.y0 for x in words) - pad, 0)
        x1, y1 = min(max(x.x1 for x in words) + pad, w), min(max(x.y1 for x in words) + pad, h)
        crop = cv2.resize(self.gray[y0:y1, x0:x1], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        config = (
            "--psm 7 -c load_system_dawg=0 -c load_freq_dawg=0 "
            f"-c tessedit_char_whitelist={whitelist}"
        )
        text = pytesseract.image_to_string(crop, lang="eng", config=config).strip()
        return text or None


def read_page(img: Image.Image, lang: str = "por") -> Page:
    gray = preprocess(img)
    return Page(group_lines(ocr_words(gray, lang)), gray)
