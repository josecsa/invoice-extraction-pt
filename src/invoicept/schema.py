"""Invoice data model.

The model is deliberately permissive: it accepts whatever the extractor produced,
so that an inconsistent invoice can still be represented and then explained by
:func:`invoicept.validate.validate`. Type coercion (strings to Decimal and dates)
happens here; business rules live in the validator.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

# VAT rates in mainland Portugal (Código do IVA, art. 18).
VAT_RATES = (Decimal("6"), Decimal("13"), Decimal("23"))


class Party(BaseModel):
    name: str | None = None
    nif: str | None = None
    address: str | None = None


class LineItem(BaseModel):
    description: str = ""
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    vat_rate: Decimal | None = None
    net_amount: Decimal | None = None


class VatLine(BaseModel):
    rate: Decimal | None = None
    base: Decimal | None = None
    amount: Decimal | None = None


class Invoice(BaseModel):
    invoice_number: str | None = None
    atcud: str | None = None
    issue_date: date | None = None
    supplier: Party = Field(default_factory=Party)
    customer: Party = Field(default_factory=Party)
    lines: list[LineItem] = Field(default_factory=list)
    vat_breakdown: list[VatLine] = Field(default_factory=list)
    net_total: Decimal | None = None
    vat_total: Decimal | None = None
    gross_total: Decimal | None = None
    currency: str = "EUR"


# Fields compared one-to-one during evaluation.
HEADER_FIELDS = (
    "invoice_number",
    "atcud",
    "issue_date",
    "supplier.nif",
    "customer.nif",
    "net_total",
    "vat_total",
    "gross_total",
)


def get_field(invoice: Invoice, path: str):
    value = invoice
    for part in path.split("."):
        value = getattr(value, part)
    return value
