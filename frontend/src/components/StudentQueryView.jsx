import React, { useEffect, useRef, useState } from 'react';
import { askQuestion, ApiError } from '../api.js';
import { CitationList } from './CitationList.jsx';

const OFFLINE_EXCERPT_PREFIX = 'Offline source excerpt (no generated answer):';

const SUGGESTED_QUESTIONS = [
  {
    q: 'What is Agile Manifesto and its four core values?',
    subject: 'Agile Software Development',
  },
  {
    q: 'Compare Scrum and Extreme Programming (XP) methodologies',
    subject: 'Agile Software Development',
  },
  {
    q: 'Explain functions and three levels of management',
    subject: 'Industrial Management',
  },
  {
    q: 'Calculate Break-Even Point with fixed and variable costs',
    subject: 'Industrial Management',
  },
  {
    q: 'Explain McCulloch-Pitts neuron model for XOR logic',
    subject: 'Soft Computing',
  },
  {
    q: 'What is Genetic Algorithm and crossover techniques?',
    subject: 'Soft Computing',
  },
  {
    q: 'Explain Diffie-Hellman key exchange algorithm',
    subject: 'Cryptography',
  },
  {
    q: 'Differentiate symmetric AES and asymmetric RSA cryptography',
    subject: 'Cryptography',
  },
];

/**
 * Renders inline markdown bold (**text**) and inline code (`code`) safely.
 */
function renderInlineMarkdown(text) {
  if (!text) return null;
  const parts = text.split(/\*\*(.*?)\*\*/gs);
  return parts.map((part, i) => {
    if (i % 2 === 1) {
      return (
        <strong key={i} className="answer-strong">
          {part}
        </strong>
      );
    }
    return part;
  });
}

/**
 * Parses structured academic answers into Question and Solution sections without truncating nested ### headings.
 */
export function parseAcademicAnswer(text) {
  if (!text) return { question: null, answer: '' };

  const qMarker = /###\s*(?:📋\s*)?(?:Identified Syllabus Question|Matched Exam Question|Matched Syllabus Topic)/i;
  const aMarker = /###\s*(?:💡\s*)?(?:Grounded Academic Answer & Core Concepts|Grounded Academic Answer|Academic Answer & Core Concepts|Academic Answer|Core Concepts)/i;

  const qMatch = qMarker.exec(text);
  const afterQ = qMatch ? text.slice(qMatch.index + qMatch[0].length) : null;
  const aMatch = afterQ !== null ? aMarker.exec(afterQ) : null;

  if (qMatch && aMatch) {
    const rawQuestion = afterQ.slice(0, aMatch.index).trim();
    const rawAnswer = afterQ.slice(aMatch.index + aMatch[0].length).trim();

    let meta = '';
    let questionText = rawQuestion;
    const metaMatch = rawQuestion.match(/^\*\*\[(.*?)\]\*\*\s*([\s\S]*)$/);
    if (metaMatch) {
      meta = metaMatch[1].trim();
      questionText = metaMatch[2].trim();
    }
    questionText = questionText.replace(/^[*_"]+|[*_"]+$/g, '').trim();

    return {
      question: {
        meta,
        text: questionText,
      },
      answer: rawAnswer,
    };
  }

  return {
    question: null,
    answer: text,
  };
}

/**
 * Parses a structured list item label without breaking hyphenated technical terms (e.g. McCulloch-Pitts).
 * Returns `{ heading, body }` only for explicit `**Title:** ...` or `Title: ...` formats; otherwise returns `{ heading: null, body }`.
 */
function splitListHeading(content) {
  const boldHeadingMatch = content.match(/^\*\*([^*]+?)\*\*\s*(?:[:–—]\s*)?(.*)$/);
  if (boldHeadingMatch) {
    const heading = boldHeadingMatch[1].replace(/:$/, '').trim();
    const rest = (boldHeadingMatch[2] || '').replace(/^:\s*/, '').trim();
    return { heading, body: rest };
  }

  const colonHeadingMatch = content.match(/^([^:\n]{2,64}):\s+(.*)$/);
  if (colonHeadingMatch && !/^https?$/i.test(colonHeadingMatch[1])) {
    return {
      heading: colonHeadingMatch[1].trim(),
      body: colonHeadingMatch[2].trim(),
    };
  }

  return { heading: null, body: content };
}

function renderListEntry(item, key) {
  if (item.kind === 'numbered') {
    const { heading, body } = splitListHeading(item.content);
    return (
      <div key={key} className="academic-point-card">
        <span className="point-number-badge">{item.num}</span>
        <div className="point-content">
          {heading ? (
            <>
              <strong className="point-heading">{heading}{body ? ': ' : ''}</strong>
              {body && <span className="point-desc">{renderInlineMarkdown(body)}</span>}
            </>
          ) : (
            <span className="point-desc">{renderInlineMarkdown(body)}</span>
          )}
        </div>
      </div>
    );
  }

  const { heading, body } = splitListHeading(item.content);
  return (
    <div key={key} className="academic-bullet-card">
      <span className="bullet-disc" aria-hidden="true">•</span>
      <div className="bullet-content">
        {heading ? (
          <>
            <strong className="point-heading">{heading}{body ? ': ' : ''}</strong>
            {body && <span className="point-desc">{renderInlineMarkdown(body)}</span>}
          </>
        ) : (
          <span className="point-desc">{renderInlineMarkdown(body)}</span>
        )}
      </div>
    </div>
  );
}

/**
 * Enhanced answer renderer: cleanly separates Identified Exam Question and Grounded Academic Answer
 * while preserving hyphenated technical words, single-newline lists, and nested headings.
 */
export function FormattedAnswer({ text }) {
  if (!text) return null;

  const { question, answer } = parseAcademicAnswer(text);
  const paragraphs = answer.split(/\n{2,}/).filter((p) => p.trim());

  const renderParagraphBlock = (para, pIdx) => {
    const trimmedPara = para.trim();

    if (trimmedPara.startsWith('$$') && trimmedPara.endsWith('$$')) {
      return (
        <div key={pIdx} className="math-display-card">
          <code>{trimmedPara.slice(2, -2).trim()}</code>
        </div>
      );
    }

    const lines = trimmedPara.split('\n').map((l) => l.trim()).filter(Boolean);
    if (lines.length === 0) return null;

    if (/^#{3,4}\s+/.test(lines[0])) {
      const headingText = lines[0].replace(/^#{3,4}\s+/, '').trim();
      const rest = lines.slice(1).join('\n');
      return (
        <div key={pIdx} className="solution-subtitle-block">
          <h4 className="solution-subtitle">{headingText}</h4>
          {rest && renderParagraphBlock(rest, `${pIdx}-sub`)}
        </div>
      );
    }

    if (/^\*\*[^*]+\*\*:?$/.test(lines[0])) {
      return (
        <div key={pIdx} className="solution-subtitle-block">
          <h4 className="solution-subtitle">{lines[0].replace(/\*\*/g, '').trim()}</h4>
          {lines.slice(1).length > 0 && renderParagraphBlock(lines.slice(1).join('\n'), `${pIdx}-body`)}
        </div>
      );
    }

    if (/^Question\s+\d+/i.test(lines[0])) {
      return (
        <div key={pIdx} className="legacy-question-highlight">
          <span className="legacy-q-tag">EXAM TOPIC</span>
          <strong>{trimmedPara}</strong>
        </div>
      );
    }

    const nodes = [];
    let textBuffer = [];

    const flushText = (suffix) => {
      if (textBuffer.length === 0) return;
      nodes.push(
        <p key={`${pIdx}-txt-${suffix}`} className="solution-text-line">
          {renderInlineMarkdown(textBuffer.join('\n'))}
        </p>
      );
      textBuffer = [];
    };

    lines.forEach((line, lIdx) => {
      const numMatch = line.match(/^(\d+)\.\s+(.+)$/);
      const bulletMatch = line.match(/^[-*•]\s+(.+)$/);
      if (numMatch) {
        flushText(lIdx);
        nodes.push(renderListEntry({ kind: 'numbered', num: numMatch[1], content: numMatch[2] }, `${pIdx}-n-${lIdx}`));
      } else if (bulletMatch) {
        flushText(lIdx);
        nodes.push(renderListEntry({ kind: 'bullet', content: bulletMatch[1] }, `${pIdx}-b-${lIdx}`));
      } else {
        textBuffer.push(line);
      }
    });
    flushText('end');

    return nodes.length === 1 ? nodes[0] : <div key={pIdx} className="solution-paragraph-group">{nodes}</div>;
  };

  return (
    <div className="academic-answer-container">
      {/* 1. Distinct Identified Syllabus / Exam Question Callout */}
      {question && (
        <section className="matched-question-card" aria-label="Identified Exam Question">
          <div className="section-badge question-badge">
            <span className="badge-icon" aria-hidden="true">📋</span>
            <span className="badge-title">Identified Syllabus / Examination Question</span>
          </div>
          {question.meta && (
            <div className="question-meta-bar">
              <span className="meta-tag">{question.meta}</span>
            </div>
          )}
          <blockquote className="matched-question-text">
            &ldquo;{question.text}&rdquo;
          </blockquote>
        </section>
      )}

      {/* 2. Distinct Grounded Academic Answer & Core Concepts */}
      <section className="grounded-solution-card" aria-label="Grounded Academic Answer">
        <div className="section-badge solution-badge">
          <span className="badge-icon" aria-hidden="true">💡</span>
          <span className="badge-title">Grounded Academic Answer &amp; Core Concepts</span>
        </div>

        <div className="solution-body">
          {paragraphs.map((para, pIdx) => renderParagraphBlock(para, pIdx))}
        </div>
      </section>
    </div>
  );
}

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
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef(null);
  const requestAbortRef = useRef(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      requestAbortRef.current?.abort();
    };
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!query.trim()) return;

    requestAbortRef.current?.abort();
    const controller = new AbortController();
    requestAbortRef.current = controller;

    setLoading(true);
    setError(null);
    setResult(null);
    setCopied(false);

    const payload = {
      query: query.trim(),
    };
    if (selectedSubject) {
      payload.subject = selectedSubject;
    }
    if (selectedUnit) {
      const parsedUnit = parseInt(selectedUnit, 10);
      if (Number.isNaN(parsedUnit) || parsedUnit < 1 || parsedUnit > 99) {
        setLoading(false);
        setError('Unit filter must be an integer between 1 and 99.');
        return;
      }
      payload.unit = parsedUnit;
    }

    try {
      const data = await askQuestion(payload, token, { signal: controller.signal });
      setResult(data);
    } catch (err) {
      if (err?.name === 'AbortError') return;
      if (err instanceof ApiError && err.status === 401) {
        onAuthExpired('Your session has expired. Please sign in again.', token);
      } else {
        setError(err.message || 'An error occurred while answering your question.');
      }
    } finally {
      if (requestAbortRef.current === controller) {
        setLoading(false);
      }
    }
  };

  const handleCopyAnswer = async () => {
    if (!result?.answer || !navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(result.answer);
      setCopied(true);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const isRefusal = result && (result.refused || result.answer === 'Not found in the provided sources');
  const isOfflineExcerpt = Boolean(
    result && !isRefusal && result.answer?.startsWith(OFFLINE_EXCERPT_PREFIX)
  );

  return (
    <section className="card query-card" aria-labelledby="query-heading">
      <div className="card-header-bar">
        <div>
          <p className="eyebrow">COURSE QUESTIONS</p>
          <h2 id="query-heading">Ask an Academic Question</h2>
          <p className="intro-text">
            Queries are matched against verified university course syllabi, notes, and past examination papers.
          </p>
        </div>
        <div className="verification-badge" title="Responses include source citations">
          <span className="shield-icon">🛡️</span>
          <span>Source Citations</span>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="form query-form">
        {/* Quick-Select Subject Pills */}
        <div className="subject-pills-container">
          <span className="pills-label">Approved Subjects:</span>
          <div className="subject-pills" role="group" aria-label="Quick Select Subject">
            <button
              type="button"
              className={`pill ${selectedSubject === '' ? 'pill-active' : ''}`}
              onClick={() => setSelectedSubject('')}
              disabled={loading}
            >
              All Subjects
            </button>
            {subjects.map((sub) => (
              <button
                key={sub}
                type="button"
                className={`pill ${selectedSubject === sub ? 'pill-active' : ''}`}
                onClick={() => setSelectedSubject(selectedSubject === sub ? '' : sub)}
                disabled={loading}
              >
                {sub}
              </button>
            ))}
          </div>
        </div>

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
          <div className="label-with-hint">
            <label htmlFor="query-textarea">Academic Question</label>
            <span className="char-hint">Type your syllabus or exam query</span>
          </div>
          <textarea
            id="query-textarea"
            rows="3"
            required
            placeholder="e.g. What is Agile Manifesto and its core values? / Explain Break-Even Point formula"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={loading}
          />
        </div>

        {/* Suggested Questions */}
        <div className="suggested-questions-box">
          <span className="suggested-label">💡 Suggested Questions:</span>
          <div className="suggested-chips">
            {SUGGESTED_QUESTIONS.filter((sq) => !selectedSubject || sq.subject === selectedSubject).map((sq, i) => (
              <button
                key={i}
                type="button"
                className="chip-button"
                onClick={() => {
                  setQuery(sq.q);
                  setSelectedSubject(sq.subject);
                }}
                disabled={loading}
              >
                {sq.q}
              </button>
            ))}
          </div>
        </div>

        <button type="submit" className="button button-primary" disabled={loading || !query.trim()}>
          {loading ? (
            <span className="spinner-text">
              <span className="spinner-dot" /> Searching Course Sources...
            </span>
          ) : (
            '🔍 Ask Question'
          )}
        </button>
      </form>

      {error && (
        <div className="alert alert-error" role="alert" aria-live="assertive">
          <strong>Query Error:</strong> {error}
        </div>
      )}

      {loading && (
        <div className="loading-state" aria-busy="true" aria-live="polite">
          <div className="loading-shimmer" />
          <p>
            <strong>Retrieving syllabus & exam sources...</strong>
            <br />
            Matching keywords and semantic vectors across approved GLA University papers.
          </p>
        </div>
      )}

      {result && !loading && (
        <article className="result-card" aria-labelledby="answer-heading">
          <div className="result-header">
            <div className="result-title-group">
              <h3 id="answer-heading">Grounded Academic Answer</h3>
              {!isRefusal && (
                <div className="grounding-pills">
                  <span className="badge badge-success">
                    {isOfflineExcerpt ? '📄 Source Excerpt (Offline Mode)' : '✓ Grounded in Sources'}
                  </span>
                  {result.citations && result.citations.length > 0 && (
                    <span className="badge badge-neutral">
                      📚 {result.citations.length} Verified {result.citations.length === 1 ? 'Source' : 'Sources'}
                    </span>
                  )}
                </div>
              )}
            </div>

            {!isRefusal && (
              <button
                type="button"
                onClick={handleCopyAnswer}
                className="button button-secondary button-small copy-btn"
                title="Copy answer to clipboard"
              >
                {copied ? '✓ Copied' : '📋 Copy Answer'}
              </button>
            )}
          </div>

          {isRefusal ? (
            <div className="alert alert-refusal" role="alert">
              <strong>Refusal Notice:</strong>
              <p className="refusal-text">Not found in the provided sources</p>
              <p className="refusal-subtext">
                The assistant strictly refuses ungrounded questions to prevent hallucinating exam answers.
              </p>
            </div>
          ) : (
            <div className="answer-wrapper">
              <FormattedAnswer text={result.answer} />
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
