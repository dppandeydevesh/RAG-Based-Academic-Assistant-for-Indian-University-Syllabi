import React, { useEffect, useRef, useState } from 'react';
import { ingestDocument, ApiError } from '../api.js';

/**
 * Faculty/Admin document ingestion panel.
 * Submits PDF/DOCX course documents to POST /ingest.
 * Displays returned status, source file, chunk counts, and warnings.
 * Never displays internal filesystem paths.
 */
export function AdminUploadView({ token, subjects, onAuthExpired }) {
  const [file, setFile] = useState(null);
  const [subject, setSubject] = useState(subjects[0] || '');
  const activeSubject = subjects.includes(subject) ? subject : (subjects[0] || '');
  const [docType, setDocType] = useState('notes');
  const [unit, setUnit] = useState('');
  const [year, setYear] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const fileInputRef = useRef(null);
  const uploadAbortRef = useRef(null);

  useEffect(() => {
    return () => {
      uploadAbortRef.current?.abort();
    };
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!file || !activeSubject || !docType) return;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('subject', activeSubject);
    formData.append('doc_type', docType);

    if (unit) {
      const parsedUnit = parseInt(unit, 10);
      if (Number.isNaN(parsedUnit) || parsedUnit < 1 || parsedUnit > 99) {
        setError('Syllabus unit must be an integer between 1 and 99.');
        return;
      }
      formData.append('unit', parsedUnit);
    }
    if (year) {
      const parsedYear = parseInt(year, 10);
      if (Number.isNaN(parsedYear) || parsedYear < 1900 || parsedYear > 2200) {
        setError('Academic / exam year must be between 1900 and 2200.');
        return;
      }
      formData.append('year', parsedYear);
    }

    uploadAbortRef.current?.abort();
    const controller = new AbortController();
    uploadAbortRef.current = controller;

    setLoading(true);
    setError(null);
    setResult(null);

    try {
      const data = await ingestDocument(formData, token, { signal: controller.signal });
      setResult(data);
      // Reset file input after successful ingestion
      setFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    } catch (err) {
      if (err?.name === 'AbortError') return;
      if (err instanceof ApiError && err.status === 401) {
        onAuthExpired('Your session has expired. Please sign in again.', token);
      } else {
        setError(err.message || 'Failed to ingest and index document.');
      }
    } finally {
      if (uploadAbortRef.current === controller) {
        setLoading(false);
      }
    }
  };

  return (
    <section className="card admin-card" aria-labelledby="upload-heading">
      <div className="header-badge-row">
        <p className="eyebrow">FACULTY &amp; CURRICULUM MANAGEMENT</p>
        <span className="role-badge role-admin">Admin Only</span>
      </div>
      <h2 id="upload-heading">Upload Course Documents</h2>
      <p className="intro-text">
        Upload university syllabus, lecture notes, or past examination papers (PDF or DOCX). Uploaded documents are
        processed and made available for student questions.
      </p>

      <form onSubmit={handleSubmit} className="form upload-form">
        <div className="form-group">
          <label htmlFor="upload-file-input">Course Document (PDF or DOCX)</label>
          <input
            ref={fileInputRef}
            id="upload-file-input"
            type="file"
            accept=".pdf,.docx"
            required
            disabled={loading}
            onChange={(e) => setFile(e.target.files?.[0] || null)}
          />
        </div>

        <div className="filter-row">
          <div className="form-group flex-1">
            <label htmlFor="upload-subject-select">Subject</label>
            <select
              id="upload-subject-select"
              required
              value={activeSubject}
              onChange={(e) => setSubject(e.target.value)}
              disabled={loading || subjects.length === 0}
            >
              {subjects.length === 0 && <option value="">No subjects available</option>}
              {subjects.map((sub) => (
                <option key={sub} value={sub}>
                  {sub}
                </option>
              ))}
            </select>
          </div>

          <div className="form-group flex-1">
            <label htmlFor="upload-doc-type-select">Document Type</label>
            <select
              id="upload-doc-type-select"
              required
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              disabled={loading}
            >
              <option value="notes">Lecture Notes (notes)</option>
              <option value="syllabus">Syllabus (syllabus)</option>
              <option value="pyq">Previous Year Questions (pyq)</option>
              <option value="manual">Lab / Course Manual (manual)</option>
            </select>
          </div>
        </div>

        <div className="filter-row">
          <div className="form-group flex-1">
            <label htmlFor="upload-unit-input">Syllabus Unit (Optional, 1–99)</label>
            <input
              id="upload-unit-input"
              type="number"
              min="1"
              max="99"
              placeholder="e.g. 1"
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              disabled={loading}
            />
          </div>

          <div className="form-group flex-1">
            <label htmlFor="upload-year-input">Academic / Exam Year (Optional)</label>
            <input
              id="upload-year-input"
              type="number"
              min="1900"
              max="2200"
              placeholder="e.g. 2026"
              value={year}
              onChange={(e) => setYear(e.target.value)}
              disabled={loading}
            />
          </div>
        </div>

        <button
          type="submit"
          className="button button-primary"
          disabled={loading || !file || !activeSubject || !docType}
        >
          {loading ? 'Processing document...' : 'Upload Document'}
        </button>
      </form>

      {error && (
        <div className="alert alert-error" role="alert" aria-live="assertive">
          <strong>Ingestion Error:</strong> {error}
        </div>
      )}

      {loading && (
        <div className="loading-state" aria-busy="true" aria-live="polite">
          <p>Processing your document. Please wait for the upload result.</p>
        </div>
      )}

      {result && !loading && (
        <article className="result-card ingest-result" aria-labelledby="ingest-result-heading">
          <div className="result-header">
            <h3 id="ingest-result-heading">Ingestion Outcome</h3>
            <span className={`status-badge status-${result.status}`}>{result.status.toUpperCase()}</span>
          </div>

          <dl className="result-details">
            <dt>Source Document:</dt>
            <dd>📄 {result.source_file}</dd>

            <dt>Indexed Chunks:</dt>
            <dd>
              <strong>{result.chunks_indexed}</strong> new / <strong>{result.chunks_total}</strong> total
            </dd>

            {result.replaced_chunks > 0 && (
              <>
                <dt>Replaced Chunks:</dt>
                <dd>{result.replaced_chunks} obsolete chunks removed</dd>
              </>
            )}
          </dl>

          {result.warnings && result.warnings.length > 0 && (
            <div className="warnings-box">
              <strong>Advisory Notices:</strong>
              <ul>
                {result.warnings.map((warn, i) => (
                  <li key={i}>{warn}</li>
                ))}
              </ul>
            </div>
          )}
        </article>
      )}
    </section>
  );
}
