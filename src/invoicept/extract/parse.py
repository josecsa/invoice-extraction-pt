"""Parsing of OCR tokens into numbers and dates, Portuguese conventions.

Amounts are written ``1.234,56`` (dot for thousands, comma for decimals). OCR often
turns the comma into a dot or drops it, and confuses letters with digits. Money
columns on an invoice always print two decimals, which lets ``4115`` be read back
as ``41,15``.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

CONFUSIONS = str.maketrans(
    {
        "O": "0",
        "o": "0",
        "D": "0",
        "Q": "0",
        "l": "1",
        "I": "1",
        "i": "1",
        "|": "1",
        "!": "1",
        "S": "5",
        "s": "5",
        "B": "8",
        "Z": "2",
        "z": "2",
        "g": "9",
        "q": "9",
    }
)

MONEY = re.compile(r"-?[0-9OolIS][0-9OolIS.,\s]*[0-9OolIS](?=\s*€|\s*$|\s)")
RATE = re.compile(r"(\d{1,2})\s*%")
DATE_DMY = re.compile(r"(\d{2})\s*[-/.]\s*(\d{2})\s*[-/.]\s*(\d{4})")
DATE_YMD = re.compile(r"(\d{4})\s*-\s*(\d{2})\s*-\s*(\d{2})")


def fix_digits(token: str) -> str:
    """Map look-alike letters to digits, only in tokens that are mostly digits already."""
    core = token.strip()
    digits = sum(c.isdigit() for c in core)
    letters = sum(c.isalpha() for c in core)
    if not core or digits == 0 or digits < letters:
        return core
    return core.translate(CONFUSIONS)


def parse_money(text: str | None) -> Decimal | None:
    if not text:
        return None
    s = fix_digits(text.replace("€", "").replace(" ", "").strip(" :;"))
    s = s.rstrip(".,")
    if not s or not re.fullmatch(r"-?[\d.,]+", s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")
    m = re.fullmatch(r"([\d.,]*?)[.,](\d{2})", s)
    if m:  # last separator followed by two digits is the decimal mark
        whole = re.sub(r"[.,]", "", m.group(1)) or "0"
        value = f"{whole}.{m.group(2)}"
    elif re.fullmatch(r"\d+", s) and len(s) >= 3:  # decimal mark lost
        value = f"{s[:-2]}.{s[-2:]}"
    else:
        return None
    try:
        out = Decimal(value)
    except InvalidOperation:
        return None
    return -out if neg else out


def parse_number(text: str | None) -> Decimal | None:
    """Quantities: integers or up to two decimals, comma or dot."""
    if not text:
        return None
    s = fix_digits(text).replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d{1,3})?", s):
        return None
    return Decimal(s)


def parse_rate(text: str | None) -> Decimal | None:
    if not text:
        return None
    m = RATE.search(fix_digits(text.replace("%", " %")).replace(" %", "%"))
    return Decimal(m.group(1)) if m else None


def find_money(text: str) -> list[Decimal]:
    out = []
    for token in re.split(r"\s+", text.replace("€", " ")):
        value = parse_money(token)
        if value is not None and re.search(r"[.,]", token):
            out.append(value)
    return out


def parse_date(text: str) -> date | None:
    for rx, order in ((DATE_YMD, (0, 1, 2)), (DATE_DMY, (2, 1, 0))):
        for m in rx.finditer(fix_digits(text) if len(text) < 14 else text):
            y, mth, d = (int(m.group(i + 1)) for i in order)
            try:
                return date(y, mth, d)
            except ValueError:
                continue
    return None
