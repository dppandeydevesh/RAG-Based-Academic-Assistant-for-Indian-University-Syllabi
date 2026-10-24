# Implementation decisions

## First checkpoint boundary

The brief's final instruction requests scaffold + ingestion/tests, followed by
the next milestone plan before continuing. This checkpoint implements that
scope. Empty future modules and an honest UI shell are intentional. Ingestion is
local CLI/library only until admin authentication exists. No unprotected upload
route, dummy answers, fake refusal pipeline, or fabricated evaluation results.

## Local storage choices

Choose **Qdrant local mode**, behind a vector-store interface, and **SQLite** for
metadata/auth. These match the permitted stack and avoid requiring a separate
database service for the live student demo. They are planned, not installed or
implemented in this checkpoint. A local Qdrant client should have a single owning
backend process; assess concurrency when indexing is added. JSON currently serves
as the small, inspectable handoff between ingestion and later indexing.

## Subject scope

Provisional names are Database Management Systems, Operating Systems, and Computer
Networks. They are configuration examples, not verified GLA syllabus claims. The
team must replace/approve them and supply authorized material. Configuration
requires exactly three or four distinct subjects.

## Page truth

PDF chunks use original, one-based physical page indices, including gaps for
unreadable/blank pages. DOCX extraction has no layout engine, so only manual page
breaks and direct `page_break_before` create logical pages. Stale stored rendered
breaks are ignored. Every DOCX page/chunk carries `page_kind=docx_logical` and a
warning. Final citations must display this distinction or require a PDF export.
No claim is made to recreate Word pagination or OCR embedded DOCX images.

Reference: [python-docx rendered page-break documentation](https://python-docx.readthedocs.io/en/latest/api/text.html#renderedpagebreak-objects).

## Chunking and tags

Use regex words/punctuation as an explicit approximation to tokens, default 450
with 60 overlap. This remains deterministic without downloading a model or adding
a second tokenizer. Do not describe these counts as Gemini/BGE model tokens.
Windows never cross pages, unit headings, or explicit `Topic:`/`Topic -` headings;
short sections are retained. Headings support `Unit`/`Module`, Arabic numbers, and
Roman I-X. Arbitrary heading styles/topic inference are not supported.

An observed OCR smoke run read `UNIT I` as `UNIT |`. Unrecognized Roman/OCR unit
labels reset the detected unit to null (or retain an explicitly supplied file
tag), rather than guessing or inheriting a previous unit. Adjacent unit/topic
headings stay with their first content block instead of creating heading-only chunks.

Detected unit/topic carry forward across pages. Missing units remain null with a
warning. An explicit upload unit is an assertion; detected conflicts are rejected.
The original heading stays in the chunk text. Mathematical symbols and line-end
hyphens are retained; NFC normalization avoids changing superscripts.

## OCR and resource limits

Use PyMuPDF native text first, then render low-text pages and call pytesseract.
No OCR call is made on sufficiently text-rich pages. Pixel, file-size, page-count,
DOCX expanded-size/member-count, and per-page OCR-time limits bound common failures.
This is local-demo processing, not a hardened untrusted-file service. Add background
jobs, process-level isolation/time limits, and authenticated upload limits before
exposing file parsing beyond a trusted local faculty workflow.

References: [PyMuPDF page extraction/rendering](https://pymupdf.readthedocs.io/en/latest/page.html),
[pytesseract timeout and language options](https://pypi.org/project/pytesseract/).

## Caches and identities

Document identity includes content, filename, and tags to prevent cache hits from
leaking stale subject/year/provenance. Cache keys additionally include settings and
pipeline version. Chunk identities include document identity, ordinal, metadata,
and text; they are stable for identical processing. Cache writes use a temporary
file and atomic replacement; invalid caches are recomputed. There are no model
calls, so embedding reuse and API retry/backoff remain next-milestone work.

## Evaluation honesty

Original synthetic examples test mechanics only. The real test set and drafts
must come from supplied material. Twenty drafts per subject yield fewer than the
required 100 questions with three or four subjects; the team must add more reviewed
items and at least 15 out-of-scope questions. Keep calibration and held-out splits
separate. Do not tune refusal thresholds on final evaluation results. Missing
credentials/models/corpus must become explicit failed/skipped experiment records,
not zero-valued or invented performance measurements.

