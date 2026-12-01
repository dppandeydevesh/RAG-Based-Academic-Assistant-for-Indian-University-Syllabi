.PHONY: setup test test-ocr lint format sample ingest-sample index-sample run frontend-install frontend-dev frontend-build eval eval-validate

PYTHON := .venv/bin/python

setup:
	uv sync --frozen

test:
	$(PYTHON) -m pytest -m "not ocr"

test-ocr:
	$(PYTHON) -m pytest -m ocr

lint:
	.venv/bin/ruff check backend data/sample eval
	.venv/bin/ruff format --check backend data/sample eval

format:
	.venv/bin/ruff format backend data/sample eval
	.venv/bin/ruff check --fix backend data/sample eval

sample:
	$(PYTHON) data/sample/generate.py

ingest-sample: sample
	SUBJECTS='["Soft Computing","Agile Software Development","Industrial Management","Database Management Systems"]' $(PYTHON) -m app.ingestion.cli data/sample/generated/synthetic_dbms.pdf --subject "Database Management Systems" --doc-type notes --year 2026 --output data/processed/sample.json

index-sample: ingest-sample
	SUBJECTS='["Soft Computing","Agile Software Development","Industrial Management","Database Management Systems"]' $(PYTHON) -m app.retrieval.cli index data/processed/sample.json

run:
	.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

frontend-install:
	cd frontend && npm ci

frontend-dev:
	cd frontend && npm run dev -- --host 127.0.0.1

frontend-build:
	cd frontend && npm run build

eval:
	$(PYTHON) -m eval.cli run --questions eval/testset.jsonl

eval-validate:
	$(PYTHON) -m eval.cli validate --input eval/testset.jsonl
