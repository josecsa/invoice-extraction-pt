"""Draw an :class:`Invoice` as a page image in one of several layouts.

Pages are rendered at 150 dpi on A4 (1240 x 1754 px). The layouts differ in
fonts, label wording, field order, date and number formats and in how the VAT
summary is shown, which is where rule-based extractors usually break.
Layout ``serif`` is kept out of development and used only as an unseen layout
in the evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .. import qr
from ..schema import Invoice

FONT_DIRS = (Path("/usr/share/fonts/truetype"), Path("/usr/share/fonts"), Path("/Library/Fonts"))
W, H = 1240, 1754
MARGIN = 80


def find_font(name: str) -> Path:
    for root in FONT_DIRS:
        hits = sorted(root.rglob(name)) if root.exists() else []
        if hits:
            return hits[0]
    raise FileNotFoundError(f"font {name} not found; install fonts-dejavu and fonts-liberation")


@dataclass(frozen=True)
class Layout:
    name: str
    regular: str
    bold: str
    size: int
    date_format: str
    euro_suffix: bool
    labels: dict[str, str]
    columns: tuple[str, str, str, str, str]
    vat_style: str  # "table" or "inline"


LAYOUTS: dict[str, Layout] = {
    "classic": Layout(
        "classic",
        "DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf",
        22,
        "%d-%m-%Y",
        True,
        {
            "title": "FATURA",
            "number": "N.º:",
            "date": "Data:",
            "atcud": "ATCUD:",
            "supplier_nif": "NIF:",
            "customer": "Cliente:",
            "customer_nif": "NIF:",
            "vat_title": "Resumo do IVA",
            "net": "Total Ilíquido",
            "vat": "Total IVA",
            "gross": "Total a Pagar",
        },
        ("Descrição", "Qtd.", "Preço Unit.", "IVA", "Valor"),
        "table",
    ),
    "modern": Layout(
        "modern",
        "LiberationSans-Regular.ttf",
        "LiberationSans-Bold.ttf",
        23,
        "%Y-%m-%d",
        False,
        {
            "title": "Fatura n.º",
            "number": "",
            "date": "Data de emissão:",
            "atcud": "ATCUD:",
            "supplier_nif": "Contribuinte:",
            "customer": "Adquirente",
            "customer_nif": "NIF adquirente:",
            "vat_title": "",
            "net": "Subtotal",
            "vat": "IVA",
            "gross": "Total (EUR)",
        },
        ("Artigo", "Quant.", "Preço", "Taxa", "Total"),
        "inline",
    ),
    "compact": Layout(
        "compact",
        "DejaVuSansMono.ttf",
        "DejaVuSansMono-Bold.ttf",
        20,
        "%d/%m/%Y",
        False,
        {
            "title": "FATURA",
            "number": "",
            "date": "Data",
            "atcud": "ATCUD",
            "supplier_nif": "NIPC",
            "customer": "Cliente",
            "customer_nif": "Contribuinte n.º",
            "vat_title": "Quadro de IVA",
            "net": "Base tributável",
            "vat": "Valor IVA",
            "gross": "TOTAL",
        },
        ("Descrição", "Qtd", "P.Unit", "%IVA", "Total"),
        "table",
    ),
    "serif": Layout(
        "serif",
        "LiberationSerif-Regular.ttf",
        "LiberationSerif-Bold.ttf",
        24,
        "%d.%m.%Y",
        True,
        {
            "title": "Fatura",
            "number": "Documento:",
            "date": "Emitida em:",
            "atcud": "Código ATCUD:",
            "supplier_nif": "N.º Contribuinte:",
            "customer": "Exmo(s). Sr(s).",
            "customer_nif": "N.º Contribuinte:",
            "vat_title": "",
            "net": "Valor líquido",
            "vat": "Total de IVA",
            "gross": "Valor a pagar",
        },
        ("Designação", "Quantidade", "Preço unitário", "Taxa IVA", "Montante"),
        "inline",
    ),
}
DEV_LAYOUTS = ("classic", "modern", "compact")


def fmt_money(value: Decimal, euro: bool) -> str:
    whole, cents = f"{value:.2f}".split(".")
    sign = "-" if whole.startswith("-") else ""
    digits = whole.lstrip("-")
    groups = []
    while digits:
        groups.insert(0, digits[-3:])
        digits = digits[:-3]
    text = f"{sign}{'.'.join(groups)},{cents}"
    return f"{text} €" if euro else text


def fmt_qty(value: Decimal) -> str:
    if value == value.to_integral_value():
        return str(int(value))
    return f"{value:.2f}".replace(".", ",")


class Pen:
    def __init__(self, layout: Layout):
        self.img = Image.new("L", (W, H), 255)
        self.draw = ImageDraw.Draw(self.img)
        self.reg = ImageFont.truetype(str(find_font(layout.regular)), layout.size)
        self.bold = ImageFont.truetype(str(find_font(layout.bold)), layout.size)
        self.big = ImageFont.truetype(str(find_font(layout.bold)), int(layout.size * 1.6))
        self.line_h = int(layout.size * 1.45)

    def text(self, x, y, s, font=None, align="left"):
        font = font or self.reg
        if align == "right":
            x -= self.draw.textlength(s, font=font)
        elif align == "center":
            x -= self.draw.textlength(s, font=font) / 2
        self.draw.text((x, y), s, fill=0, font=font)

    def rule(self, y, x0=MARGIN, x1=W - MARGIN, width=2):
        self.draw.line((x0, y, x1, y), fill=0, width=width)


def _table(pen: Pen, layout: Layout, inv: Invoice, y: int) -> int:
    cols = (MARGIN, 700, 860, 990, W - MARGIN)  # left edge of first, right edges of the rest
    euro = layout.euro_suffix
    pen.rule(y - 6)
    pen.text(cols[0], y, layout.columns[0], pen.bold)
    for c, label in zip(cols[1:], layout.columns[1:]):
        pen.text(c, y, label, pen.bold, align="right")
    y += pen.line_h
    pen.rule(y - 4, width=1)
    for line in inv.lines:
        pen.text(cols[0], y, line.description)
        pen.text(cols[1], y, fmt_qty(line.quantity), align="right")
        pen.text(cols[2], y, fmt_money(line.unit_price, False), align="right")
        pen.text(cols[3], y, f"{line.vat_rate}%", align="right")
        pen.text(cols[4], y, fmt_money(line.net_amount, euro), align="right")
        y += pen.line_h
    pen.rule(y + 2)
    return y + pen.line_h


def _vat_summary(pen: Pen, layout: Layout, inv: Invoice, y: int) -> int:
    euro = layout.euro_suffix
    if layout.vat_style == "table":
        pen.text(MARGIN, y, layout.labels["vat_title"], pen.bold)
        y += pen.line_h
        for label, x in (("Taxa", MARGIN), ("Incidência", 420), ("IVA", 600)):
            pen.text(x, y, label, pen.bold, align="left" if x == MARGIN else "right")
        y += pen.line_h
        for v in inv.vat_breakdown:
            pen.text(MARGIN, y, f"{v.rate}%")
            pen.text(420, y, fmt_money(v.base, euro), align="right")
            pen.text(600, y, fmt_money(v.amount, euro), align="right")
            y += pen.line_h
    else:
        for v in inv.vat_breakdown:
            pen.text(
                MARGIN,
                y,
                f"IVA {v.rate}%  Base {fmt_money(v.base, euro)}  Valor {fmt_money(v.amount, euro)}",
            )
            y += pen.line_h
    return y


def _totals(pen: Pen, layout: Layout, inv: Invoice, y: int) -> int:
    euro = layout.euro_suffix
    lab = layout.labels
    for key, value, font in (
        ("net", inv.net_total, pen.reg),
        ("vat", inv.vat_total, pen.reg),
        ("gross", inv.gross_total, pen.bold),
    ):
        pen.text(760, y, lab[key], font)
        pen.text(W - MARGIN, y, fmt_money(value, euro), font, align="right")
        y += pen.line_h
    return y


def render(inv: Invoice, layout_name: str, with_qr: bool = True) -> Image.Image:
    layout = LAYOUTS[layout_name]
    pen = Pen(layout)
    lab = layout.labels
    lh = pen.line_h
    date_s = inv.issue_date.strftime(layout.date_format)
    sup, cus = inv.supplier, inv.customer

    if layout.name == "classic":
        y = MARGIN
        pen.text(MARGIN, y, sup.name, pen.bold)
        pen.text(MARGIN, y + lh, sup.address)
        pen.text(MARGIN, y + 2 * lh, f"{lab['supplier_nif']} {sup.nif}")
        pen.text(W - MARGIN, y, lab["title"], pen.big, align="right")
        pen.text(W - MARGIN, y + 2 * lh, f"{lab['number']} {inv.invoice_number}", align="right")
        pen.text(W - MARGIN, y + 3 * lh, f"{lab['date']} {date_s}", align="right")
        pen.text(W - MARGIN, y + 4 * lh, f"{lab['atcud']} {inv.atcud}", align="right")
        y += 6 * lh
        pen.text(MARGIN, y, lab["customer"], pen.bold)
        pen.text(MARGIN, y + lh, cus.name)
        if cus.address:
            pen.text(MARGIN, y + 2 * lh, cus.address)
        pen.text(MARGIN, y + 3 * lh, f"{lab['customer_nif']} {cus.nif}")
        y += 5 * lh
    elif layout.name == "modern":
        pen.draw.rectangle((0, 0, W, 130), fill=225)
        pen.text(MARGIN, 45, sup.name, pen.big)
        y = 160
        pen.text(MARGIN, y, sup.address)
        pen.text(MARGIN, y + lh, f"{lab['supplier_nif']} {sup.nif}")
        y += 3 * lh
        pen.text(MARGIN, y, f"{lab['title']} {inv.invoice_number}", pen.bold)
        pen.text(MARGIN, y + lh, f"{lab['date']} {date_s}")
        pen.text(MARGIN, y + 2 * lh, f"{lab['atcud']} {inv.atcud}")
        pen.text(680, y, lab["customer"], pen.bold)
        pen.text(680, y + lh, cus.name)
        pen.text(680, y + 2 * lh, f"{lab['customer_nif']} {cus.nif}")
        y += 4 * lh
    elif layout.name == "compact":
        y = MARGIN
        pen.text(MARGIN, y, sup.name.upper(), pen.bold)
        pen.text(MARGIN, y + lh, sup.address)
        pen.text(MARGIN, y + 2 * lh, f"{lab['supplier_nif']} {sup.nif}")
        y += 4 * lh
        pen.text(MARGIN, y, f"{lab['title']} {inv.invoice_number}", pen.bold)
        pen.text(MARGIN, y + lh, f"{lab['date']} {date_s}")
        pen.text(MARGIN, y + 2 * lh, f"{lab['atcud']} {inv.atcud}")
        pen.text(MARGIN, y + 3 * lh, f"{lab['customer']} {cus.name}")
        pen.text(MARGIN, y + 4 * lh, f"{lab['customer_nif']} {cus.nif}")
        y += 6 * lh
    else:  # serif
        y = MARGIN
        pen.text(W - MARGIN, y, sup.name, pen.bold, align="right")
        pen.text(W - MARGIN, y + lh, sup.address, align="right")
        pen.text(W - MARGIN, y + 2 * lh, f"{lab['supplier_nif']} {sup.nif}", align="right")
        y += 4 * lh
        pen.text(W // 2, y, lab["title"], pen.big, align="center")
        y += 2 * lh
        pen.text(MARGIN, y, f"{lab['number']} {inv.invoice_number}")
        pen.text(MARGIN, y + lh, f"{lab['date']} {date_s}")
        pen.text(MARGIN, y + 2 * lh, f"{lab['atcud']} {inv.atcud}")
        pen.text(700, y, lab["customer"], pen.bold)
        pen.text(700, y + lh, cus.name)
        pen.text(700, y + 2 * lh, f"{lab['customer_nif']} {cus.nif}")
        y += 4 * lh

    y = _table(pen, layout, inv, y + lh)
    y_totals = y
    _vat_summary(pen, layout, inv, y)
    _totals(pen, layout, inv, y_totals)
    pen.text(MARGIN, H - MARGIN - lh, "Processado por programa certificado n.º 0000/AT", pen.reg)
    if with_qr:  # about 35 mm wide, above the minimum of 30 mm
        code = qr.image(qr.encode(inv), 210)
        pen.img.paste(code, (W - MARGIN - code.width, H - MARGIN - lh - code.height - 20))
    return pen.img
