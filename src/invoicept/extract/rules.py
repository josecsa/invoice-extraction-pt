"""Layout-agnostic rule extractor over OCR lines.

No coordinates are hard-coded. Header fields are found by patterns that the law
fixes (document number series, ATCUD, NIF), totals by their usual Portuguese
labels, and line items by the shape of a row read from the right: amount, VAT
rate, unit price, quantity, and whatever text is left is the description.
"""

from __future__ import annotations

import re
from decimal import Decimal

from ..ocr import Line, Page, Word
from ..schema import VAT_RATES, Invoice, LineItem, Party, VatLine
from .parse import find_money, fix_digits, parse_date, parse_money, parse_number, parse_rate

DOC_NUMBER = re.compile(r"\b(FT|FS|FR|NC|ND)\s*([A-Z0-9]{1,6})\s*/\s*([0-9OoIlS]{1,6})\b")
ATCUD = re.compile(r"ATCUD\s*[:'.,;]?\s*([A-Z0-9]{6,})\s*[-–—]\s*([0-9OoIlS]{1,6})")
ATCUD_CODE = re.compile(r"([A-Z0-9]{6,})-(\d{1,6})")
NIF = re.compile(r"(?<![\d/-])([0-9OoIlSB]{9})(?![\d/-])")
COLUMN_WORDS = re.compile(
    r"descri|artigo|designa|qtd|otd|quant|pre[çc]o|p\.?unit|taxa|iva|total|valor|montante", re.I
)

TOTAL_LABELS = {
    "net_total": re.compile(
        r"total\s+il[ií]quido|subtotal|base\s+tribut[aá]vel|valor\s+l[ií]quido", re.I
    ),
    "vat_total": re.compile(r"total\s+(de\s+)?iva|valor\s+iva|^iva$", re.I),
    "gross_total": re.compile(r"total\s+a\s+pagar|total\s*\(eur\)|valor\s+a\s+pagar|^total$", re.I),
}
ANY_TOTAL = re.compile("|".join(p.pattern for p in TOTAL_LABELS.values()), re.I)
VAT_ROW = re.compile(r"^(?:iva\s*)?([0-9OoIlS]{1,2})\s*[%»*]?(?=\s+(?:base\s+)?[\d.,]+)", re.I)
# a summary row whose rate is unreadable ("ss 3,37 0,20"): short junk, then base and VAT
VAT_ROW_GARBLED = re.compile(r"^(\S{1,4})\s+(\d[\d.,]*,\d{2})\s*€?\s+(\d[\d.,]*,\d{2})\s*€?$")
MONEYISH = re.compile(r"[\d.,]*\d[\d.,]*")


def _label(segment: str) -> str:
    return re.sub(r"[-\d.,€\s]+$", "", segment).strip(" :").lower()


def _is_money_token(token: str) -> bool:
    return parse_money(token) is not None and bool(re.search(r"\d", token))


def _is_qty_token(token: str) -> bool:
    return parse_number(token) is not None or (len(token) == 1 and not token.isalnum())


def _is_header_row(line: Line) -> bool:
    words = {m.group(0).lower() for m in COLUMN_WORDS.finditer(line.text)}
    return len(words) >= 3 and not find_money(line.text)


def _garbled_rate(token: str) -> Decimal | None:
    """A rate whose % sign was lost or read as a digit: "23", "134" (13%), "64" (6%).

    Prices and amounts always print a decimal separator, so a short bare integer in
    this column is a rate, not money.
    """
    if not re.fullmatch(r"\d{1,3}", token):
        return None
    for cand in (token, token[:-1]):
        if cand and Decimal(cand) in VAT_RATES:
            return Decimal(cand)
    return None


def parse_item(line: Line) -> LineItem | None:
    """Read a table row from the right; tolerate a lost quantity or VAT rate."""
    tokens = [t for t in line.text.replace("€", " ").split() if t]
    if len(tokens) < 3 or not _is_money_token(tokens[-1]):
        return None
    amount = parse_money(tokens[-1])
    i = len(tokens) - 2

    rate = None
    if "%" in tokens[i]:
        rate = parse_rate(tokens[i])
        i -= 1
    elif (garbled := _garbled_rate(tokens[i])) is not None or not _is_money_token(tokens[i]):
        # rate printed but misread ("e", "2", "134" for "13%"), or without the % sign
        rate = garbled
        i -= 1
    if i < 1 or not MONEYISH.fullmatch(tokens[i]):
        return None
    price = parse_money(tokens[i])  # None if a digit was lost ("6,2"); repair recomputes it
    i -= 1

    quantity = None
    if i >= 1 and _is_qty_token(tokens[i]):
        quantity = parse_number(tokens[i])
        i -= 1
    description = " ".join(tokens[: i + 1])
    if not re.search(r"[A-Za-zÀ-ÿ]{3}", description):
        return None
    return LineItem(
        description=description,
        quantity=quantity,
        unit_price=price,
        vat_rate=rate,
        net_amount=amount,
    )


def _totals(lines: list[Line]) -> dict[str, Decimal]:
    found: dict[str, Decimal] = {}
    for line in lines:
        segs = line.segments
        for i, seg in enumerate(segs):
            label = _label(seg)
            for field, rx in TOTAL_LABELS.items():
                if field in found or not rx.search(label):
                    continue
                values = find_money(seg[len(label) :]) or find_money(seg)
                if not values and i + 1 < len(segs):
                    nxt = segs[i + 1].replace("€", "").strip()
                    values = [v for v in [parse_money(nxt)] if v is not None]
                if values:
                    found[field] = values[0]
                break
    return found


def _vat_rows(lines: list[Line]) -> list[VatLine]:
    rows = []
    for line in lines:
        left = []
        for seg in line.segments:  # stop where the totals column starts
            if ANY_TOTAL.search(_label(seg)):
                break
            left.append(seg)
        text = " ".join(left).strip()
        m = VAT_ROW.match(text)
        if not m or not fix_digits(m.group(1)).isdigit():
            if g := VAT_ROW_GARBLED.match(text):
                rows.append(
                    VatLine(rate=None, base=parse_money(g.group(2)), amount=parse_money(g.group(3)))
                )
            continue
        rest = text[m.end() :]
        tokens = [t for t in re.split(r"[\s€]+", rest) if re.search(r"\d", t)]
        values = [parse_money(t) for t in tokens]
        rows.append(
            VatLine(
                rate=Decimal(fix_digits(m.group(1))),
                base=values[0] if len(values) > 0 else None,
                amount=values[1] if len(values) > 1 else None,
            )
        )
    return rows


def _words_after(line: Line, pattern: str) -> list[Word]:
    """Words of the same segment that follow the first word matching ``pattern``."""
    for group in line.groups:
        for i, word in enumerate(group):
            if re.search(pattern, word.text):
                return group[i + 1 :]
    return []


def _seq(value: str | None) -> str | None:
    return (
        value.rsplit("/", 1)[-1]
        if value and "/" in value
        else (value.rsplit("-", 1)[-1] if value else None)
    )


def _header_codes(page: Page, inv: Invoice) -> None:
    numbers: list[str] = []
    atcuds: list[str] = []
    for line in page.lines:
        if not numbers and (m := DOC_NUMBER.search(line.text)):
            numbers.append(f"{m.group(1)} {m.group(2)}/{int(fix_digits(m.group(3)))}")
            words = _words_after(line, rf"^{m.group(1)}$")
            again = page.reread(words, "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/")
            if again and (r := re.fullmatch(r"([A-Z0-9]{1,6})/(\d{1,6})", again.replace(" ", ""))):
                numbers.insert(0, f"{m.group(1)} {r.group(1)}/{int(r.group(2))}")
        if not atcuds and (m := ATCUD.search(line.text)):
            atcuds.append(f"{m.group(1)}-{int(fix_digits(m.group(2)))}")
            again = page.reread(_words_after(line, r"ATCUD"))
            if again and (r := ATCUD_CODE.fullmatch(again.replace(" ", ""))):
                atcuds.insert(0, f"{r.group(1)}-{int(r.group(2))}")
        if inv.issue_date is None:
            inv.issue_date = parse_date(line.text)
    # The ATCUD ends with the document's sequence number, so the two readings check
    # each other: prefer the pair whose sequence numbers agree (second readings first).
    pairs = [(n, a) for n in numbers or [None] for a in atcuds or [None]]
    agreeing = [p for p in pairs if p[0] and p[1] and _seq(p[0]) == _seq(p[1])]
    inv.invoice_number, inv.atcud = (agreeing or pairs)[0]


def extract(page: Page | list[Line]) -> Invoice:
    if not isinstance(page, Page):
        page = Page(page)
    lines = page.lines
    inv = Invoice()
    header_end = next((i for i, ln in enumerate(lines) if _is_header_row(ln)), None)
    if header_end is None:  # no column titles found: start at the first row that parses
        header_end = next((i for i, ln in enumerate(lines) if parse_item(ln)), len(lines)) - 1
    header, body = lines[: max(header_end, 0)], lines[header_end + 1 :]

    _header_codes(Page(header, page.gray), inv)

    nifs = []
    for line in header:
        for seg in line.segments:
            if "ATCUD" in seg.upper():
                continue
            for m in NIF.finditer(seg):
                digits = fix_digits(m.group(1))
                if digits.isdigit() and sum(c.isdigit() for c in m.group(1)) >= 7:
                    nifs.append(digits)
    if header:
        inv.supplier = Party(name=header[0].segments[0], nif=nifs[0] if nifs else None)
    if len(nifs) > 1:
        inv.customer = Party(nif=nifs[1])

    items_end = next(
        (
            i
            for i, ln in enumerate(body)
            if VAT_ROW.match(ln.text)
            or ANY_TOTAL.search(_label(ln.segments[0]))
            or any(ANY_TOTAL.search(_label(s)) for s in ln.segments)
            or re.search(r"resumo|quadro", ln.text, re.I)
        ),
        len(body),
    )
    for line in body[:items_end]:
        if (item := parse_item(line)) is not None:
            inv.lines.append(item)
    tail = body[items_end:]
    inv.vat_breakdown = _vat_rows(tail)
    for field, value in _totals(tail).items():
        setattr(inv, field, value)
    return inv
