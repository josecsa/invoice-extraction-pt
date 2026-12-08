"""Benchmark: generated invoices, every layout and noise level, scored field by field.

The headline question is not only "how many fields are right" but "how many wrong
invoices would be booked without anyone looking". An invoice is *accepted* when it
passes every validation rule; a *silent error* is an accepted invoice that still
differs from the ground truth.
"""

from __future__ import annotations

import json
import random
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .pipeline import process_invoice
from .schema import HEADER_FIELDS, Invoice, get_field
from .synth import LAYOUTS, NOISE_LEVELS, degrade, random_invoice, render
from .synth.render import DEV_LAYOUTS

# Free-text identifiers without a checksum; every other field is a number, a date or a NIF.
DOCUMENT_CODES = ("invoice_number", "atcud")


@dataclass
class Case:
    seed: int
    layout: str
    noise: str
    qr: bool


def line_key(line) -> tuple:
    return (line.quantity, line.unit_price, line.vat_rate, line.net_amount)


def score(pred: Invoice, truth: Invoice) -> dict:
    fields = {f: get_field(pred, f) == get_field(truth, f) for f in HEADER_FIELDS}
    pred_lines = sorted(map(line_key, pred.lines), key=str)
    true_lines = sorted(map(line_key, truth.lines), key=str)
    fields["lines"] = pred_lines == true_lines
    correct_lines = sum(min(pred_lines.count(k), true_lines.count(k)) for k in set(true_lines))
    return {
        "fields": fields,
        "line_hits": correct_lines,
        "line_pred": len(pred_lines),
        "line_true": len(true_lines),
        "exact": all(fields.values()),
    }


def run_case(case: Case) -> dict:
    from . import qr
    from .extract.rules import extract
    from .ocr import read_page
    from .pipeline import blank

    truth = random_invoice(random.Random(case.seed))
    page = degrade(
        render(truth, case.layout, with_qr=case.qr), case.noise, random.Random(case.seed * 7 + 1)
    )
    t0 = time.perf_counter()
    payload, box = qr.read(page)
    from_qr = qr.parse(payload) if payload else None
    raw = extract(read_page(blank(page, box)))
    modes = {
        "raw": process_invoice(raw, use_repair=False),
        "repaired": process_invoice(raw, use_repair=True),
        "full": process_invoice(raw, use_repair=True, from_qr=from_qr),
    }
    elapsed = time.perf_counter() - t0
    out = {
        "seed": case.seed,
        "layout": case.layout,
        "noise": case.noise,
        "qr_printed": case.qr,
        "qr_read": from_qr is not None,
        "seconds": elapsed,
    }
    for name, result in modes.items():
        out[name] = {
            **score(result.invoice, truth),
            "accepted": result.status == "accepted",
            "corrections": len(result.corrections),
        }
    return out


def summarise(rows: list[dict], mode: str) -> dict:
    n = len(rows)
    field_names = list(rows[0][mode]["fields"])
    acc = {f: sum(r[mode]["fields"][f] for r in rows) / n for f in field_names}
    hits = sum(r[mode]["line_hits"] for r in rows)
    pred = sum(r[mode]["line_pred"] for r in rows)
    true = sum(r[mode]["line_true"] for r in rows)
    precision, recall = hits / max(pred, 1), hits / max(true, 1)
    accepted = [r for r in rows if r[mode]["accepted"]]
    silent = [r for r in accepted if not r[mode]["exact"]]
    silent_money = [
        r
        for r in accepted
        if any(not ok for f, ok in r[mode]["fields"].items() if f not in DOCUMENT_CODES)
    ]
    return {
        "n": n,
        "field_accuracy": acc,
        "line_f1": 2 * precision * recall / max(precision + recall, 1e-9),
        "exact": sum(r[mode]["exact"] for r in rows) / n,
        "accepted": len(accepted) / n,
        "silent_errors": len(silent) / n,
        "silent_errors_excluding_codes": len(silent_money) / n,
        "silent_error_rate_of_accepted": len(silent) / max(len(accepted), 1),
    }


def run(n_per_cell: int, workers: int, seed0: int = 1000) -> list[dict]:
    cases = [
        Case(seed0 + i, layout, noise, with_qr)
        for with_qr in (False, True)
        for layout in LAYOUTS
        for noise in NOISE_LEVELS
        for i in range(n_per_cell)
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_case, cases, chunksize=4))


MODES = ("raw", "repaired", "full")
MODE_LABELS = {"raw": "OCR + rules", "repaired": "+ repair", "full": "+ QR + repair"}


def report(rows: list[dict]) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        qr_part = "qr" if r["qr_printed"] else "noqr"
        split = "dev" if r["layout"] in DEV_LAYOUTS else "unseen"
        for key in (f"{split}/{r['noise']}", f"{split}/all"):
            groups[f"{qr_part}/{key}"].append(r)
        groups[f"{qr_part}/all/{r['noise']}"].append(r)
        groups[f"{qr_part}/all/all"].append(r)
        groups[f"layout/{r['layout']}/{qr_part}"].append(r)
    out = {
        name: {mode: summarise(g, mode) for mode in MODES}
        | {"qr_read": sum(r["qr_read"] for r in g) / len(g)}
        for name, g in sorted(groups.items())
    }
    secs = sorted(r["seconds"] for r in rows)
    out["latency_seconds"] = {"p50": secs[len(secs) // 2], "p95": secs[int(len(secs) * 0.95)]}
    out["n_pages"] = len(rows)
    return out


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _row(label: list[str], s: dict) -> str:
    header = [v for k, v in s["field_accuracy"].items() if k != "lines"]
    cells = [
        pct(sum(header) / len(header)),
        f"{s['line_f1']:.3f}",
        pct(s["exact"]),
        pct(s["accepted"]),
        pct(s["silent_errors"]),
        pct(s["silent_errors_excluding_codes"]),
    ]
    return "| " + " | ".join(label + cells) + " |"


COLUMNS = (
    "| Header fields | Line items F1 | Invoice exact | Auto-accepted | Silent errors "
    "| Silent errors, amounts and NIFs |"
)


def markdown_ocr(summary: dict) -> str:
    """Pages without a QR code: what OCR, rules and repair achieve on their own."""
    lines = [
        "| Layouts | Noise | Pipeline " + COLUMNS,
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for split in ("dev", "unseen"):
        for noise in (*NOISE_LEVELS, "all"):
            key = f"noqr/{split}/{noise}"
            for mode in ("raw", "repaired"):
                lines.append(_row([split, noise, MODE_LABELS[mode]], summary[key][mode]))
    return "\n".join(lines)


def markdown_qr(summary: dict) -> str:
    """Pages with the fiscal QR code, all layouts."""
    lines = [
        "| Noise | QR read | Pipeline " + COLUMNS,
        "|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for noise in (*NOISE_LEVELS, "all"):
        g = summary[f"qr/all/{noise}"]
        for mode in ("repaired", "full"):
            lines.append(_row([noise, pct(g["qr_read"]), MODE_LABELS[mode]], g[mode]))
    return "\n".join(lines)


def field_table(summary: dict) -> str:
    raw = summary["noqr/all/all"]["raw"]["field_accuracy"]
    fixed = summary["noqr/all/all"]["repaired"]["field_accuracy"]
    full = summary["qr/all/all"]["full"]["field_accuracy"]
    rows = ["| Field | OCR + rules | + repair | With QR code |", "|---|---:|---:|---:|"]
    for f in raw:
        rows.append(f"| `{f}` | {pct(raw[f])} | {pct(fixed[f])} | {pct(full[f])} |")
    return "\n".join(rows)


def write(rows: list[dict], out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = report(rows)
    (out_dir / "cases.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    (out_dir / "summary.md").write_text(
        "Pages without a QR code:\n\n"
        + markdown_ocr(summary)
        + "\n\nPages with the fiscal QR code:\n\n"
        + markdown_qr(summary)
        + "\n\nPer field:\n\n"
        + field_table(summary)
        + "\n"
    )
    return summary
