import React, { useEffect, useRef, useState } from 'react';

/**
 * Formats extracted source snippets cleanly without flattening structured exam questions.
 */
function formatSnippetParagraphs(snippet) {
  if (!snippet) return [];
  const cleaned = snippet.trim().replace(/^["“]+|["”]+$/g, '');
  const blocks = cleaned.split(/\n{2,}/).filter((b) => b.trim());
  return blocks.map((block) =>
    block
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
      .reduce((lines, line) => {
        const isBoundary =
          /^(?:UNIT|MODULE|Topic|Question\s+\d+|Q\d+|[-*•]|\d+\.)/i.test(line) ||
          lines.length === 0;
        if (isBoundary) {
          lines.push(line);
        } else {
          lines[lines.length - 1] = `${lines[lines.length - 1]} ${line}`;
        }
        return lines;
      }, [])
  );
}

/**
 * Renders verified citations in a separate source section with gold index badges.
 * Explicitly distinguishes physical PDF pages from DOCX logical section breaks.
 * Never synthesizes external links or unverified score labels.
 */
export function CitationList({ citations = [], activeSourceIndex = null, onHoverSource }) {
  const [copiedId, setCopiedId] = useState(null);
  const timerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const handleCopySnippet = async (chunkId, snippet) => {
    if (!navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(snippet);
      setCopiedId(chunkId);
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => setCopiedId(null), 2000);
    } catch {
      setCopiedId(null);
    }
  };

  const uniqueFiles = new Set(citations.map((c) => c.source_file)).size;

  if (citations.length === 0) {
    return (
      <aside className="sources" aria-label="Source citations">
        <div className="sources-head-row">
          <h2>Source citations (0)</h2>
          <span className="sources-sub">No documents</span>
        </div>
        <p className="sources-empty">No verifiable source passage was used for this response.</p>
      </aside>
    );
  }

  return (
    <aside className="sources" aria-label="Sources">
      <div className="sources-head-row">
        <h2>Source citations ({citations.length})</h2>
        <span className="sources-sub">
          {uniqueFiles} {uniqueFiles === 1 ? 'document' : 'documents'}
        </span>
      </div>

      <ul className="sources-list">
        {citations.map((c, idx) => {
          const isDocx = c.page_kind === 'docx_logical';
          const pageBadge =
            c.page_kind === 'pdf_page'
              ? `Page ${c.page} (physical PDF)`
              : isDocx
              ? `Logical page ${c.page} (DOCX logical page — not verified physical page)`
              : `Page ${c.page} (${c.page_kind})`;

          const unitLabel =
            c.unit !== null && c.unit !== undefined ? `Unit ${c.unit}` : 'Unit not assigned';
          const sourceTypeLabels = {
            syllabus: 'Syllabus',
            notes: 'Lecture notes',
            pyq: 'Previous-year paper',
            manual: 'Manual',
          };
          const sourceType = sourceTypeLabels[c.doc_type] || 'Course source';
          const chunkKey = c.chunk_id || `cit-${idx}`;
          const isActive = activeSourceIndex === idx;
          const paragraphs = formatSnippetParagraphs(c.snippet);

          return (
            <li
              key={chunkKey}
              id={`src-${idx + 1}`}
              className={`source ${isActive ? 'active' : ''}`}
              onMouseEnter={() => onHoverSource?.(idx)}
              onMouseLeave={() => onHoverSource?.(null)}
            >
              <div className="source-head">
                <span className="source-n">{idx + 1}</span>
                <div className="source-title-group">
                  <span className="source-title">{c.source_file}</span>
                  <span className="source-type-tag">{sourceType}</span>
                  {c.year && <span className="source-type-tag">{c.year}</span>}
                </div>
              </div>

              <div className="source-where">
                <span>{unitLabel}</span>
                <span aria-hidden="true"> · </span>
                <span className={isDocx ? 'source-page-warn' : ''}>{pageBadge}</span>
              </div>

              <blockquote className="source-quote">
                {paragraphs.map((lines, pIdx) => (
                  <p key={pIdx} className="source-quote-para">
                    {lines.map((line, lIdx) => (
                      <React.Fragment key={lIdx}>
                        {lIdx > 0 && <br />}
                        {line}
                      </React.Fragment>
                    ))}
                  </p>
                ))}
              </blockquote>

              <div className="source-actions">
                <button
                  type="button"
                  className="snippet-copy-btn"
                  onClick={() => handleCopySnippet(chunkKey, c.snippet)}
                  title="Copy citation text"
                >
                  {copiedId === chunkKey ? '✓ Copied' : 'Copy snippet'}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
