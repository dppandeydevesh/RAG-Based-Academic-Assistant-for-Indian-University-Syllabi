# Local knowledge-base data

Only original synthetic sample source and instructions belong in Git.
Faculty and team material must be licensed/authorized for use and kept local.

- `sample/`: committed generator for original synthetic documents; generated binaries are ignored.
- `raw/<subject>/`: local faculty PDFs/DOCX files (ignored).
- `processed/`: CLI ingestion JSON output (ignored).
- `cache/ingestion/`: content/configuration-addressed extraction and chunk cache (ignored).
- `cache/embeddings/`, `qdrant/`, `metadata.sqlite3`: reserved for later milestones (ignored).

Choose three or four faculty-approved subjects in `.env`. The default names are
provisional examples, not a claim about GLA's official syllabus. Convert DOCX to
PDF when exact physical-page citations are required. Check OCR and unit tags
manually before accepting any source into the final knowledge base.

