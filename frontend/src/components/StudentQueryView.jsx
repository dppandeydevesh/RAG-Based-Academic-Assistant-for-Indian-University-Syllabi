import React, { useState } from 'react';
import { askQuestion, ApiError } from '../api.js';
import { CitationList } from './CitationList.jsx';

/**
 * Student query interface: submits academic questions to POST /ask.
 * Renders server answers verbatim and renders exact refusal without ungrounded additions.
 */
export function StudentQueryView({ token, subjects, onAuthExpired }) {
  const [query, setQuery] = useState('');
  const [selectedSubject, setSelectedSubject] = useState('');
  const [selectedUnit, setSelectedUnit] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!query.trim()) return;

    setLoading(true);
    setError(null);

    const payload = {
      query: query.trim(),
    };
    if (selectedSubject) {
      payload.subject = selectedSubject;
    }
    if (selectedUnit) {
      const parsedUnit = parseInt(selectedUnit, 10);
      if (!isNaN(parsedUnit) && parsedUnit >= 1) {
        payload.unit = parsedUnit;
      }
    }

    try {
      const data = await askQuestion(payload, token);
      setResult(data);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onAuthExpired('Your session has expired. Please sign in again.');
      } else {
        setError(err.message || 'An error occurred while answering your question.');
      }
    } finally {
      setLoading(false);
    }
  };

  const isRefusal = result && (result.refused || result.answer === 'Not found in the provided sources');

  return (
    <section className="card query-card" aria-labelledby="query-heading">
      <p className="eyebrow">GROUNDED RETRIEVAL &amp; GENERATION</p>
      <h2 id="query-heading">Ask an Academic Question</h2>
      <p className="intro-text">
        Queries are matched against ingested university course syllabi, notes, and past examination papers.
      </p>

      <form onSubmit={handleSubmit} className="form query-form">
        <div className="filter-row">
          <div className="form-group flex-1">
            <label htmlFor="subject-select">Subject Filter (Optional)</label>
            <select
              id="subject-select"
              value={selectedSubject}
              onChange={(e) => setSelectedSubject(e.target.value)}
              disabled={loading}
            >
              <option value="">All Approved Subjects</option>
              {subjects.map((sub) => (
                <option key={sub} value={sub}>
                  {sub}
                </option>
              ))}
            </select>
          </div>

          <div className="form-group w-unit">
            <label htmlFor="unit-input">Unit (Optional)</label>
            <input
              id="unit-input"
              type="number"
              min="1"
              max="99"
              placeholder="e.g. 1"
              value={selectedUnit}
              onChange={(e) => setSelectedUnit(e.target.value)}
              disabled={loading}
            />
          </div>
        </div>

        <div className="form-group">
          <label htmlFor="query-textarea">Question</label>
          <textarea
            id="query-textarea"
            rows="3"
            required
            placeholder="e.g. What is normal distribution in engineering mathematics?"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={loading}
          />
        </div>

        <button type="submit" className="button button-primary" disabled={loading || !query.trim()}>
          {loading ? 'Searching Sources & Generating Answer...' : 'Ask Question'}
        </button>
      </form>

      {error && (
        <div className="alert alert-error" role="alert" aria-live="assertive">
          <strong>Query Error:</strong> {error}
        </div>
      )}

      {loading && (
        <div className="loading-state" aria-busy="true" aria-live="polite">
          <p>Retrieving evidence from vector store and generating citation-grounded response...</p>
        </div>
      )}

      {result && !loading && (
        <article className="result-card" aria-labelledby="answer-heading">
          <h3 id="answer-heading">Answer</h3>
          {isRefusal ? (
            <div className="alert alert-refusal" role="alert">
              <strong>Refusal Notice:</strong>
              <p className="refusal-text">Not found in the provided sources</p>
            </div>
          ) : (
            <div className="answer-text">
              <p>{result.answer}</p>
            </div>
          )}

          {result.citations && result.citations.length > 0 && !isRefusal && (
            <CitationList citations={result.citations} />
          )}
        </article>
      )}
    </section>
  );
}
