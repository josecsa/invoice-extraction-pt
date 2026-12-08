.PHONY: install samples eval test lint serve docker

install:
	pip install -e ".[dev]"

samples:
	invoicept generate --n 12 --noise light --out data/samples

# Full benchmark (600 pages, about 10 minutes on 4 cores). Rewrites the README results.
eval:
	invoicept evaluate --n 25 --out results --update-readme README.md

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

serve:
	invoicept serve

docker:
	docker build -t invoicept .
