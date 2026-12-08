"""Business-rule validation for extracted invoices.

Every rule here is something a Portuguese accounts-payable clerk would check by
hand. The point is not only to reject bad documents but to say *which* field is
suspect, so that a reviewer looks at one number instead of the whole page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from . import nif
from .schema import VAT_RATES, Invoice

CENT = Decimal("0.01")
# Rounding per line is allowed by the tax authority, so sums may drift by a few cents.
TOLERANCE = Decimal("0.02")

INVOICE_NUMBER = re.compile(r"^(FT|FS|FR|NC|ND) [A-Z0-9]+/(\d+)$")
ATCUD = re.compile(r"^[A-Z0-9]{8,}-(\d+)$")


@dataclass(frozen=True)
class Issue:
    field: str
    code: str
    message: str


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def close(a: Decimal, b: Decimal, tol: Decimal = TOLERANCE) -> bool:
    return abs(a - b) <= tol


LINE_FIELDS = ("quantity", "unit_price", "vat_rate", "net_amount")


def lines_by_rate(inv: Invoice) -> dict[Decimal, Decimal]:
    """Net amount per VAT rate, over the lines that have both."""
    out: dict[Decimal, Decimal] = {}
    for line in inv.lines:
        if line.vat_rate is not None and line.net_amount is not None:
            out[line.vat_rate] = out.get(line.vat_rate, Decimal(0)) + line.net_amount
    return out


def validate(inv: Invoice) -> list[Issue]:
    issues: list[Issue] = []
    add = issues.append

    for field in ("invoice_number", "atcud", "issue_date", "net_total", "vat_total", "gross_total"):
        if getattr(inv, field) is None:
            add(Issue(field, "missing", f"{field} not found"))

    if inv.invoice_number and not INVOICE_NUMBER.match(inv.invoice_number):
        add(Issue("invoice_number", "format", f"unexpected format: {inv.invoice_number!r}"))
    if inv.atcud:
        m = ATCUD.match(inv.atcud)
        if not m:
            add(Issue("atcud", "format", f"unexpected format: {inv.atcud!r}"))
        elif inv.invoice_number and (n := INVOICE_NUMBER.match(inv.invoice_number)):
            if int(m.group(1)) != int(n.group(2)):
                add(Issue("atcud", "sequence", "ATCUD sequence does not match invoice number"))

    if not inv.supplier.nif:
        add(Issue("supplier.nif", "missing", "supplier NIF not found"))
    for field in ("supplier.nif", "customer.nif"):
        value = getattr(inv, field.split(".")[0]).nif
        if value and not nif.is_valid(value):
            hint = nif.near_valid(value)
            extra = f"; possible readings: {', '.join(hint)}" if hint else ""
            add(Issue(field, "checksum", f"invalid NIF {value}{extra}"))

    if not inv.lines:
        add(Issue("lines", "missing", "no line items found"))
    lines_complete = True
    for i, line in enumerate(inv.lines):
        where = f"lines[{i}]"
        missing = [f for f in LINE_FIELDS if getattr(line, f) is None]
        for f in missing:
            add(Issue(f"{where}.{f}", "missing", f"{f} not read"))
        if missing:
            lines_complete = False
            continue
        if line.vat_rate not in VAT_RATES:
            add(Issue(f"{where}.vat_rate", "rate", f"{line.vat_rate}% is not a mainland rate"))
        if not close(money(line.quantity * line.unit_price), line.net_amount):
            add(Issue(f"{where}.net_amount", "arithmetic", "quantity x unit price != amount"))

    if inv.lines and lines_complete:
        by_rate = lines_by_rate(inv)
        lines_net = sum(by_rate.values(), Decimal(0))
        if inv.net_total is not None and not close(lines_net, inv.net_total):
            add(
                Issue(
                    "net_total", "sum", f"lines add up to {lines_net}, total says {inv.net_total}"
                )
            )
        declared = {v.rate: v for v in inv.vat_breakdown if v.rate is not None}
        for rate, base in by_rate.items():
            if rate in declared and declared[rate].base is not None:
                if not close(declared[rate].base, base):
                    add(Issue(f"vat_breakdown[{rate}].base", "sum", "base differs from its lines"))

    for v in inv.vat_breakdown:
        if None in (v.rate, v.base, v.amount):
            add(Issue(f"vat_breakdown[{v.rate}]", "missing", "incomplete VAT summary row"))
        elif not close(money(v.base * v.rate / 100), v.amount):
            add(Issue(f"vat_breakdown[{v.rate}].amount", "arithmetic", "base x rate != VAT amount"))
    amounts = [v.amount for v in inv.vat_breakdown]
    if amounts and None not in amounts and inv.vat_total is not None:
        vat_sum = sum(amounts, Decimal(0))
        if not close(vat_sum, inv.vat_total):
            add(
                Issue(
                    "vat_total",
                    "sum",
                    f"breakdown adds up to {vat_sum}, total says {inv.vat_total}",
                )
            )

    if None not in (inv.net_total, inv.vat_total, inv.gross_total):
        if not close(inv.net_total + inv.vat_total, inv.gross_total):
            add(Issue("gross_total", "sum", "net + VAT != gross"))

    return issues
