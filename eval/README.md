# Evaluation workflow

The local harness validates a human-reviewed JSONL question set, scores recorded
predictions, and writes a CSV plus a Markdown run-status summary. It does not
invent predictions, run a Gemini judge, or claim the planned experiments were
performed.

## Inputs still needed

- `testset.jsonl`: at least 100 reviewed questions split between `dev` and `test`,
  including at least 15 out-of-scope questions. Each answerable row needs its
  reviewed answer, subject, source file, page, and one or more relevant chunk IDs.
  Keep unit `null` if the source does not establish it. Out-of-scope rows must use
  the exact refusal text and null source/page/unit.
- One prediction file per experiment under `eval/predictions/`, named after the
  experiment ID in `experiment_matrix.json`. Each row has `id`, `answer`, boolean
  `refused`, `retrieved_chunk_ids`, `cited_chunk_ids`, and `citations` containing
  `source_file` and `page`.
- A sidecar `<experiment-id>.meta.json` based on
  `run_metadata.template.json`, recording exact model IDs, corpus version,
  question-set SHA-256, run time, and known/estimated cost. The scorer verifies the
  hash and embedding model before accepting metrics.
- Gemini credentials in the local ignored `.env` only for provider-backed runs.
  Do not paste keys into JSONL or commit them.
- Authorized course materials indexed with provenance before RAG predictions are
  collected. The three recently attached BCSE1004 PDFs are exam questions only;
  they do not supply reviewed answer keys or evaluation labels by themselves.

## Commands

```sh
# Copy the example, edit it, and set reviewed=true only after human review.
cp eval/testset.template.jsonl eval/testset.jsonl
.venv/bin/python -m eval.cli validate --input eval/testset.jsonl --allow-incomplete

# Strictly validate the full reviewed set.
make eval-validate

# After recording every configured prediction run, score the matrix.
make eval
```

`make eval` writes `eval/results/metrics.csv` and `summary.md` when the question
set is valid. It reports development and held-out test metrics as separate rows.
Missing prediction files are recorded as `not_run`; invalid or incomplete
metadata is `failed`. It returns nonzero until all 37 planned comparisons have
recorded predictions. No metrics are emitted for missing/failed runs. A successful
score run is still only as reliable as its reviewed labels and prediction provenance.

## Metrics and interpretation

The scorer reports precision@5 and recall@5 over reviewed relevant chunk IDs,
citation accuracy by exact source file plus page, and refusal accuracy across all
questions. It does not score answer wording or claim semantic quality. The
faithfulness and relevance prompts in `judge_prompts.md` are optional; record
judge version, date, usage, and costs separately, and keep human review primary.

The planned comparison is one plain-Gemini baseline plus 36 RAG configurations:
chunk sizes 256/512/1024, Gemini or BGE embeddings, dense/BM25/hybrid RRF retrieval,
and the optional term-overlap heuristic. Chunk sizes use the project's word and
punctuation counter, not provider tokens. A plan entry is not a completed result.

Keep development and held-out test questions separate. Tune refusal thresholds on
development labels only. Synthetic smoke checks belong in a separate report from
faculty-corpus evaluation.
