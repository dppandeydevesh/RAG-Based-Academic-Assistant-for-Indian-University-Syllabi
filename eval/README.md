# Evaluation milestone contract (not implemented yet)

The first checkpoint implements ingestion only. `make eval` exits nonzero with a
clear message until the evaluation harness is implemented; no metrics exist yet.

Required later deliverables:

- `testset.jsonl`: at least 100 human-reviewed questions with `id`, `question`,
  `subject`, `unit`, `ground_truth_answer`, `source_file`, `page`; include at least
  15 out-of-scope questions, explicitly marked `should_refuse: true` with null
  source/page and the exact expected refusal. Add `reviewed` and `split` fields.
- A template and validation script; draft 20 questions per subject from ingested
  material, with human review. Those drafts alone do not meet the 100-question
  requirement for three or four subjects; the team must add the remaining items.
- Retrieval precision@k and recall@k using reviewed relevant chunk/source labels;
  citation accuracy and refusal accuracy; documented LLM judge prompts for
  faithfulness and relevance, with model/version and costs recorded.
- Explicit configurations for plain Gemini versus RAG, chunk sizes 256/512/1024,
  Gemini versus BAAI/bge-small-en-v1.5, dense versus BM25 versus hybrid, rerank off/on.
- `make eval` must run all comparisons, produce `results/*.csv` and short Markdown
  summaries, and record failed/skipped experiments without inventing results.

Keep development and held-out evaluation questions separate. Calibrate the
retrieval refusal threshold on the development split, not the final test split.
Use synthetic smoke evaluation separately from actual faculty-corpus metrics.

