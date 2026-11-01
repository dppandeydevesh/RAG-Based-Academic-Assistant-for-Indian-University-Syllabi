import React from 'react';

/**
 * Renders verified citations from stored chunk metadata.
 * Explicitly distinguishes physical PDF pages from DOCX logical section breaks.
 * Never synthesizes external links or fake page numbers.
 */
export function CitationList({ citations }) {
  if (!citations || citations.length === 0) {
    return null;
  }

  return (
    <div className="citations-container">
      <details open className="citations-details">
        <summary className="citations-summary">
          <strong>Verified Source Citations ({citations.length})</strong>
        </summary>
        <div className="citations-list" role="list">
          {citations.map((c, idx) => {
            const pageBadge =
              c.page_kind === 'pdf_page'
                ? `Page ${c.page} (physical PDF)`
                : c.page_kind === 'docx_logical'
                ? `Section Break ${c.page} (DOCX logical page — not verified physical page)`
                : `Page ${c.page} (${c.page_kind})`;

            const unitLabel = c.unit !== null && c.unit !== undefined ? `Unit ${c.unit}` : 'General';

            return (
              <article key={c.chunk_id || idx} className="citation-card" role="listitem">
                <div className="citation-header">
                  <span className="citation-file">📄 {c.source_file}</span>
                  <div className="citation-tags">
                    <span className="tag unit-tag">{unitLabel}</span>
                    <span className={`tag page-tag ${c.page_kind === 'docx_logical' ? 'docx-warn' : ''}`}>
                      {pageBadge}
                    </span>
                  </div>
                </div>
                <blockquote className="citation-snippet">“{c.snippet}”</blockquote>
                {(c.dense_score !== null || c.bm25_score !== null || c.score !== null) && (
                  <footer className="citation-scores">
                    {c.score !== null && <span>RRF Score: {c.score.toFixed(4)}</span>}
                    {c.dense_score !== null && <span>Dense Score: {c.dense_score.toFixed(4)}</span>}
                    {c.bm25_score !== null && <span>BM25 Score: {c.bm25_score.toFixed(4)}</span>}
                  </footer>
                )}
              </article>
            );
          })}
        </div>
      </details>
    </div>
  );
}
