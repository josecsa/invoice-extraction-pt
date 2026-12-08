"""Command line: generate the benchmark, extract one invoice, run the evaluation, serve."""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from pathlib import Path

from PIL import Image


def cmd_generate(args) -> None:
    from .synth import degrade, random_invoice, render

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(args.n):
        seed = args.seed + i
        inv = random_invoice(random.Random(seed))
        layout = args.layout or random.Random(seed).choice(
            ["classic", "modern", "compact", "serif"]
        )
        page = degrade(render(inv, layout, with_qr=not args.no_qr), args.noise, random.Random(seed))
        stem = f"{seed:05d}_{layout}_{args.noise}"
        page.save(out / f"{stem}.png")
        (out / f"{stem}.json").write_text(inv.model_dump_json(indent=2))
    print(f"wrote {args.n} invoices to {out}")


def cmd_extract(args) -> None:
    img = Image.open(args.image)
    if args.backend == "vlm":
        from .extract import vlm
        from .pipeline import process_invoice

        result = process_invoice(vlm.extract(img), use_repair=not args.no_repair)
    else:
        from .pipeline import process_image

        result = process_image(img, use_repair=not args.no_repair, use_qr=not args.no_qr)
    json.dump(result.to_dict(), sys.stdout, indent=2, ensure_ascii=False)
    print()


def cmd_evaluate(args) -> None:
    from .evaluate import markdown_ocr, markdown_qr, run, write

    rows = run(args.n, args.workers)
    summary = write(rows, Path(args.out))
    print(markdown_ocr(summary))
    print()
    print(markdown_qr(summary))
    if args.update_readme:
        readme = Path(args.update_readme)
        text = readme.read_text()
        block = (Path(args.out) / "summary.md").read_text().strip()
        text = re.sub(
            r"(<!-- results:start -->\n).*?(\n<!-- results:end -->)",
            lambda m: m.group(1) + block + m.group(2),
            text,
            flags=re.S,
        )
        readme.write_text(text)


def cmd_serve(args) -> None:
    import uvicorn

    uvicorn.run("invoicept.api:app", host=args.host, port=args.port)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="invoicept", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="write synthetic invoices (PNG + ground-truth JSON)")
    g.add_argument("--n", type=int, default=20)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--layout", choices=["classic", "modern", "compact", "serif"])
    g.add_argument("--noise", choices=["clean", "light", "heavy"], default="light")
    g.add_argument("--no-qr", action="store_true")
    g.add_argument("--out", default="data/samples")
    g.set_defaults(func=cmd_generate)

    e = sub.add_parser("extract", help="extract and check one invoice image")
    e.add_argument("image")
    e.add_argument("--backend", choices=["ocr", "vlm"], default="ocr")
    e.add_argument("--no-repair", action="store_true")
    e.add_argument("--no-qr", action="store_true")
    e.set_defaults(func=cmd_extract)

    v = sub.add_parser("evaluate", help="run the benchmark")
    v.add_argument("--n", type=int, default=25, help="pages per layout x noise x QR cell")
    v.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    v.add_argument("--out", default="results")
    v.add_argument("--update-readme")
    v.set_defaults(func=cmd_evaluate)

    s = sub.add_parser("serve", help="HTTP API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(func=cmd_serve)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
