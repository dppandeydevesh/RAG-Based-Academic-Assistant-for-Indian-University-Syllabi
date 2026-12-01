import React, { useEffect, useRef, useState } from 'react';

/**
 * Renders verified citations from stored chunk metadata.
 * Explicitly distinguishes physical PDF pages from DOCX logical section breaks.
 * Never synthesizes external links or fake page numbers.
 */
export function CitationList({ citations }) {
  const [copiedId, setCopiedId] = useState(null);
  const timerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  if (!citations || citations.length === 0) {
    return null;
  }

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

  return (
    <div className="citations-container">
      <details open className="citations-details">
        <summary className="citations-summary">
          <span className="summary-left">
            <span className="summary-icon" aria-hidden="true">📑</span>
            <strong>Source Citations ({citations.length})</strong>
          </span>
          <span className="summary-meta">
            {uniqueFiles} {uniqueFiles === 1 ? 'document' : 'documents'} cited
          </span>
        </summary>
        <ul className="citations-list">
          {citations.map((c, idx) => {
            const pageBadge =
              c.page_kind === 'pdf_page'
                ? `Page ${c.page} (physical PDF)`
                : c.page_kind === 'docx_logical'
                ? `Logical page ${c.page} (DOCX logical page — not verified physical page)`
                : `Page ${c.page} (${c.page_kind})`;

            const unitLabel = c.unit !== null && c.unit !== undefined ? `Unit ${c.unit}` : 'Unit not assigned';
            const chunkKey = c.chunk_id || `cit-${idx}`;

            return (
              <li key={chunkKey} className="citation-card">
                <div className="citation-header">
                  <div className="citation-file-info">
                    <span className="citation-icon" aria-hidden="true">
                      {c.source_file.endsWith('.pdf') ? '📕' : '📘'}
                    </span>
                    <span className="citation-file">{c.source_file}</span>
                  </div>
                  <div className="citation-tags">
                    <span className="tag unit-tag">{unitLabel}</span>
                    <span
                      className={`tag page-tag ${c.page_kind === 'docx_logical' ? 'docx-warn' : 'page-pdf-verified'}`}
                    >
                      {pageBadge}
                    </span>
                  </div>
                </div>

                <div className="citation-body">
                  <blockquote className="citation-snippet">“{c.snippet}”</blockquote>
                  <div className="citation-actions">
                    <button
                      type="button"
                      className="snippet-copy-btn"
                      onClick={() => handleCopySnippet(chunkKey, c.snippet)}
                      title="Copy citation text"
                    >
                      {copiedId === chunkKey ? '✓ Copied' : '📋 Copy Snippet'}
                    </button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      </details>
    </div>
  );
}
