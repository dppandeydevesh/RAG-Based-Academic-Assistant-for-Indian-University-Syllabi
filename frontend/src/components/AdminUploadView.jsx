import React, { useEffect, useRef, useState } from 'react';
import { ingestDocument, ApiError } from '../api.js';

function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Faculty document ingestion panel styled to match the editorial UI.
 * Submits PDF/DOCX course documents to POST /ingest.
 * Displays returned status, source file, chunk counts, and advisory warnings.
 */
export function AdminUploadView({ token, subjects, onAuthExpired }) {
  const [file, setFile] = useState(null);
  const [subject, setSubject] = useState(subjects[0] || '');
  const activeSubject = subjects.includes(subject) ? subject : subjects[0] || '';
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
    <section aria-labelledby="upload-heading">
      <div className="page-head">
        <div className="upload-head-meta">
          <span className="role faculty">Faculty Workspace</span>
        </div>
        <h1 id="upload-heading">Upload course documents</h1>
        <p>
          Add university syllabi, lecture notes, or past examination papers (PDF or DOCX) to the
          course index.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="panel composer" noValidate>
        <div className="field">
          <label htmlFor="upload-file-input">Course document</label>
          <div className={`file-drop ${file ? 'has-file' : ''}`}>
            <input
              ref={fileInputRef}
              id="upload-file-input"
              className="file-drop-input"
              type="file"
              accept=".pdf,.docx"
              required
              disabled={loading}
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
            <div className="file-drop-icon" aria-hidden="true">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M12 16V4m0 0-4 4m4-4 4 4" />
                <path d="M4 17v1a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-1" />
              </svg>
            </div>
            <div className="file-drop-text">
              {file ? (
                <>
                  <strong>{file.name}</strong>
                  <span>{formatFileSize(file.size)} · Click to replace</span>
                </>
              ) : (
                <>
                  <strong>Choose a PDF or DOCX file</strong>
                  <span>Maximum file size enforced by server configuration</span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="upload-grid">
          <div className="field">
            <label htmlFor="upload-subject-select">Subject</label>
            <select
              id="upload-subject-select"
              className="select"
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

          <div className="field">
            <label htmlFor="upload-doc-type-select">Document type</label>
            <select
              id="upload-doc-type-select"
              className="select"
              required
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              disabled={loading}
            >
              <option value="notes">Lecture Notes</option>
              <option value="syllabus">Syllabus</option>
              <option value="pyq">Previous Year Questions</option>
              <option value="manual">Lab / Course Manual</option>
            </select>
          </div>
        </div>

        <div className="upload-grid">
          <div className="field">
            <label htmlFor="upload-unit-input">
              Syllabus unit <span className="hint">(optional, 1–99)</span>
            </label>
            <input
              id="upload-unit-input"
              className="input"
              type="number"
              min="1"
              max="99"
              placeholder="e.g. 1"
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              disabled={loading}
            />
          </div>

          <div className="field">
            <label htmlFor="upload-year-input">
              Academic / exam year <span className="hint">(optional)</span>
            </label>
            <input
              id="upload-year-input"
              className="input"
              type="number"
              min="1900"
              max="2200"
              placeholder="e.g. 2025"
              value={year}
              onChange={(e) => setYear(e.target.value)}
              disabled={loading}
            />
          </div>
        </div>

        <div className="composer-actions">
          <span className="hint">
            Leave unit blank for multi-unit documents; unit headings are detected automatically.
          </span>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading || !file || !activeSubject || !docType}
          >
            {loading ? (
              <>
                <span className="spinner" aria-hidden="true" />
                Processing document
              </>
            ) : (
              'Upload Document'
            )}
          </button>
        </div>
      </form>

      <div className="results results-single">
        {error && (
          <div className="alert alert-error" role="alert" aria-live="assertive">
            <strong>Ingestion Error:</strong> {error}
          </div>
        )}

        {loading && (
          <div className="panel answer" aria-busy="true" aria-live="polite">
            <div className="skeleton">
              <div className="sk" style={{ width: '45%', height: '22px' }} />
              <div className="sk" style={{ width: '80%' }} />
            </div>
          </div>
        )}

        {result && !loading && (
          <article className="panel answer upload-outcome" aria-labelledby="ingest-result-heading">
            <div className="answer-top-row">
              <h2 id="ingest-result-heading" className="answer-q" style={{ marginBottom: 0 }}>
                Ingestion Outcome
              </h2>
              <span className={`tag status-${result.status}`}>{result.status.toUpperCase()}</span>
            </div>

            <dl className="result-details">
              <dt>Source document</dt>
              <dd>{result.source_file}</dd>

              <dt>Indexed chunks</dt>
              <dd>
                <strong>{result.chunks_indexed}</strong> new / <strong>{result.chunks_total}</strong> total
              </dd>

              {result.replaced_chunks > 0 && (
                <>
                  <dt>Replaced chunks</dt>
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
      </div>
    </section>
  );
}
