"""Use the redundancy inside an invoice to correct OCR mistakes.

An invoice states most numbers more than once: every line amount is quantity times
price, the lines add up to the VAT bases, the bases times the rates give the VAT,
and the totals repeat all of it. A single misread digit therefore breaks at least
one equation, and usually only one candidate value repairs all of them.

The rule is conservative on purpose: a value is changed only when exactly one
hypothesis satisfies the constraints best. Anything ambiguous is left alone and
reported by the validator, because a wrong but self-consistent invoice is worse
than a flagged one.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from decimal import Decimal

from .schema import VAT_RATES, Invoice, LineItem, VatLine
from .validate import close, lines_by_rate, money

MAX_COMBINATIONS = 4096
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Correction:
    field: str
    old: str
    new: str
    reason: str


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _cost(old, new) -> int:
    if old is None:
        return 1
    return _edit_distance(str(old), str(new))


def _exact_div(total: Decimal, by: Decimal, places: int) -> Decimal | None:
    if not by:
        return None
    q = (total / by).quantize(Decimal(1).scaleb(-places))
    return q if money(q * by) == total and q > 0 else None


def _line_hypotheses(line: LineItem) -> list[tuple[LineItem, int]]:
    """Candidate readings of one line, each with an edit cost against what was read."""
    q, p, r, a = line.quantity, line.unit_price, line.vat_rate, line.net_amount
    rates = [r] if r in VAT_RATES else list(VAT_RATES)
    rate_cost = {rate: (0 if rate == r else 1) for rate in rates}
    readings: list[tuple[Decimal, Decimal, Decimal, int]] = []

    if None not in (q, p, a) and close(money(q * p), a):
        readings.append((q, p, a, 0))
    else:
        if q is not None and p is not None:
            readings.append((q, p, money(q * p), _cost(a, money(q * p))))
        if q is not None and a is not None and (p2 := _exact_div(a, q, 2)) is not None:
            readings.append((q, p2, a, _cost(p, p2)))
        if p is not None and a is not None:
            for places in (0, 2):
                if (q2 := _exact_div(a, p, places)) is not None:
                    readings.append((q2, p, a, _cost(q, q2)))
                    break

    out = []
    seen = set()
    for (rq, rp, ra, c), rate in itertools.product(readings, rates):
        key = (rq, rp, ra, rate)
        if key in seen:
            continue
        seen.add(key)
        fixed = line.model_copy(
            update={"quantity": rq, "unit_price": rp, "net_amount": ra, "vat_rate": rate}
        )
        out.append((fixed, c + rate_cost[rate]))
    return out


def _score(lines: list[LineItem], inv: Invoice) -> int:
    """How many independent statements on the page these lines agree with."""
    by_rate: dict[Decimal, Decimal] = {}
    for line in lines:
        by_rate[line.vat_rate] = by_rate.get(line.vat_rate, Decimal(0)) + line.net_amount
    score = 0
    for v in inv.vat_breakdown:
        if v.rate in by_rate and v.base is not None and close(by_rate[v.rate], v.base):
            score += 1
        if v.rate in by_rate and v.amount is not None:
            if close(money(by_rate[v.rate] * v.rate / 100), v.amount):
                score += 1
    net = sum(by_rate.values(), Decimal(0))
    if inv.net_total is not None and close(net, inv.net_total):
        score += 1
    if inv.vat_total is not None:
        vat = sum((money(b * r / 100) for r, b in by_rate.items()), Decimal(0))
        if close(vat, inv.vat_total):
            score += 1
    return score


def _repair_lines(inv: Invoice, log: list[Correction]) -> None:
    if not inv.lines:
        return
    options = [_line_hypotheses(line) for line in inv.lines]
    if any(not o for o in options):
        return
    # keep the search bounded: lines that are already consistent have one option
    n_combos = 1
    for o in options:
        n_combos *= len(o)
    if n_combos > MAX_COMBINATIONS:
        options = [o if len(o) == 1 else sorted(o, key=lambda h: h[1])[:3] for o in options]

    best_key, best, tied = None, None, False
    for combo in itertools.product(*options):
        lines = [h[0] for h in combo]
        key = (_score(lines, inv), -sum(h[1] for h in combo))
        if best_key is None or key > best_key:
            best_key, best, tied = key, lines, False
        elif key == best_key and lines != best:
            tied = True
    if best is None or tied:
        return

    for i, (old, new) in enumerate(zip(inv.lines, best)):
        for field in ("quantity", "unit_price", "vat_rate", "net_amount"):
            before, after = getattr(old, field), getattr(new, field)
            if before != after:
                log.append(
                    Correction(f"lines[{i}].{field}", str(before), str(after), "line constraints")
                )
    inv.lines = best


def _repair_breakdown(inv: Invoice, log: list[Correction]) -> None:
    by_rate = lines_by_rate(inv)
    complete = inv.lines and all(
        None not in (x.quantity, x.unit_price, x.vat_rate, x.net_amount) for x in inv.lines
    )
    rows = []
    for v in inv.vat_breakdown:
        rate, base, amount = v.rate, v.base, v.amount
        if rate not in VAT_RATES:
            fits = [
                r
                for r in VAT_RATES
                if (
                    base is not None and amount is not None and close(money(base * r / 100), amount)
                )
                or (base is not None and r in by_rate and close(by_rate[r], base))
            ]
            if len(fits) == 1:
                log.append(
                    Correction(f"vat_breakdown[{rate}].rate", str(rate), str(fits[0]), "rate")
                )
                rate = fits[0]
        if rate in by_rate and complete:
            expected_base = by_rate[rate]
            expected_amount = money(expected_base * rate / 100)
            if base is None or (
                not close(base, expected_base)
                and amount is not None
                and close(amount, expected_amount)
            ):
                log.append(
                    Correction(
                        f"vat_breakdown[{rate}].base",
                        str(base),
                        str(expected_base),
                        "lines and VAT amount agree",
                    )
                )
                base = expected_base
            if amount is None or (
                not close(amount, expected_amount) and close(base, expected_base)
            ):
                log.append(
                    Correction(
                        f"vat_breakdown[{rate}].amount",
                        str(amount),
                        str(expected_amount),
                        "base x rate",
                    )
                )
                amount = expected_amount
        rows.append(VatLine(rate=rate, base=base, amount=amount))
    if complete:
        present = {r.rate for r in rows}
        for rate, base in sorted(by_rate.items()):
            if rate not in present:
                amount = money(base * rate / 100)
                rows.append(VatLine(rate=rate, base=base, amount=amount))
                log.append(
                    Correction(
                        f"vat_breakdown[{rate}]", "None", f"{base}/{amount}", "derived from lines"
                    )
                )
    inv.vat_breakdown = sorted(rows, key=lambda r: (r.rate is None, r.rate or 0))


def _vote(candidates: list[Decimal | None]) -> Decimal | None:
    """Value that at least two independent sources agree on, if any."""
    values = [c for c in candidates if c is not None]
    for v in values:
        if sum(close(v, w) for w in values) >= 2:
            return v
    return None


def _repair_totals(inv: Invoice, log: list[Correction]) -> None:
    complete = inv.lines and all(x.net_amount is not None for x in inv.lines)
    lines_net = sum((x.net_amount for x in inv.lines), Decimal(0)) if complete else None
    bases = [v.base for v in inv.vat_breakdown]
    amounts = [v.amount for v in inv.vat_breakdown]
    bd_net = sum(bases, Decimal(0)) if bases and None not in bases else None
    bd_vat = sum(amounts, Decimal(0)) if amounts and None not in amounts else None

    def diff(a, b):
        return a - b if None not in (a, b) else None

    def put(field, value, reason):
        old = getattr(inv, field)
        if value is not None and (old is None or not close(old, value)):
            log.append(Correction(field, str(old), str(value), reason))
            setattr(inv, field, value)

    net = _vote([inv.net_total, lines_net, bd_net, diff(inv.gross_total, inv.vat_total)])
    put("net_total", net, "majority of lines, VAT summary and totals")
    vat = _vote([inv.vat_total, bd_vat, diff(inv.gross_total, inv.net_total)])
    put("vat_total", vat, "majority of VAT summary and totals")
    if net is not None and vat is not None:
        # both parts confirmed by at least two sources: the gross total follows
        put("gross_total", net + vat, "net + VAT, both confirmed")


def repair(inv: Invoice) -> tuple[Invoice, list[Correction]]:
    inv = inv.model_copy(deep=True)
    log: list[Correction] = []
    _repair_lines(inv, log)
    _repair_breakdown(inv, log)
    _repair_totals(inv, log)
    return inv, log
