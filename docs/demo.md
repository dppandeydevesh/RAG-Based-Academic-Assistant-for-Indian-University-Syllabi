# Demo script

## Runnable now: ingestion checkpoint

1. Run `make test` and `make test-ocr`; distinguish deterministic tests from the
   real Tesseract test.
2. Run `make ingest-sample` and inspect `data/processed/sample.json`. Show the file,
   unit, page, topic, and native extraction method on a chunk.
3. Repeat the command and show `cache_hit: true` for unchanged source/settings.
4. Ingest the generated image-only PDF to a different JSON output; show `ocr`.
5. Ingest the generated DOCX; show the `docx_logical` provenance warning.
6. Pass `--unit 1` for the two-unit sample and show the deliberate tag-conflict
   error. Do not claim that rejected content was indexed.

## Final application demo questions (planned; not currently runnable)

These prompts are a walkthrough plan, not completed evaluation questions. The
CampusLab prompts refer only to the original synthetic sample. Replace/add
faculty-corpus questions after source review. No answer/metric is fabricated here.

1. “In the CampusLab example, what is Student's primary key?” Show unit I and page 1 citation.
2. “Which two attributes form Enrollment's composite primary key?” Expand the source snippet.
3. “In the seat-reservation example, which two writes must commit together?” Filter unit II.
4. “What happens if either reservation write fails?” Verify the supporting page 2 excerpt.
5. “What is our official examination date?” Demonstrate the exact unsupported-answer refusal.
6. “Describe the optimizer implementation used by CampusLab.” Demonstrate a plausible but unsupported question.
7. “What are the most repeated PYQ topics for this subject?” Requires reviewed PYQ material and implemented analytics; show counts with provenance.
8. “Create practice questions for this unit.” Requires the implemented practice generator; inspect grounding/citations.
9. “How does this answer differ from plain Gemini without retrieval?” Use the real saved baseline experiment on the same prompt; show measured results and run configuration.

Before the final demo, record the exact corpus version, model IDs, subject/unit
filters, reviewed questions, and experiment outputs. Missing input or unfinished
features must be disclosed instead of demonstrated with invented data.

