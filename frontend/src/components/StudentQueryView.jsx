import React, { useEffect, useRef, useState } from 'react';
import { askQuestion, ApiError } from '../api.js';
import { CitationList } from './CitationList.jsx';

const MAX_QUERY_LEN = 2000;
const DIRECT_EXCERPT_PREFIX = 'Offline source excerpt (no generated answer):';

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
 * Renders inline markdown bold (**text**) cleanly without injecting HTML.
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
 * Parses structured academic answers into Question and Solution sections without truncating nested headings.
 */
export function parseAcademicAnswer(text) {
  if (!text) return { question: null, answer: '' };

  let normalized = text.trim();
  if (normalized.startsWith(DIRECT_EXCERPT_PREFIX)) {
    normalized = normalized.slice(DIRECT_EXCERPT_PREFIX.length).trim();
  }
  normalized = normalized.replace(/^["“]+|["”]+$/g, '').trim();

  const qMarker =
    /###\s*(?:📋\s*)?(?:Identified Syllabus Question|Matched Exam Question|Matched Syllabus Topic)/i;
  const aMarker =
    /###\s*(?:💡\s*)?(?:Grounded Academic Answer & Core Concepts|Grounded Academic Answer|Academic Answer & Core Concepts|Academic Answer|Core Concepts)/i;

  const qMatch = qMarker.exec(normalized);
  const afterQ = qMatch ? normalized.slice(qMatch.index + qMatch[0].length) : null;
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
    answer: normalized,
  };
}

/**
 * Splits explicit bold/colon list headings without breaking hyphenated terms (e.g. McCulloch-Pitts).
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
  const { heading, body } = splitListHeading(item.content);
  if (item.kind === 'numbered') {
    return (
      <div key={key} className="academic-point-card">
        <span className="point-number-badge">{item.num}</span>
        <div className="point-content">
          {heading ? (
            <>
              <strong className="point-heading">
                {heading}
                {body ? ': ' : ''}
              </strong>
              {body && <span className="point-desc">{renderInlineMarkdown(body)}</span>}
            </>
          ) : (
            <span className="point-desc">{renderInlineMarkdown(body)}</span>
          )}
        </div>
      </div>
    );
  }

  return (
    <div key={key} className="academic-bullet-card">
      <span className="bullet-disc" aria-hidden="true">
        •
      </span>
      <div className="bullet-content">
        {heading ? (
          <>
            <strong className="point-heading">
              {heading}
              {body ? ': ' : ''}
            </strong>
            {body && <span className="point-desc">{renderInlineMarkdown(body)}</span>}
          </>
        ) : (
          <span className="point-desc">{renderInlineMarkdown(body)}</span>
        )}
      </div>
    </div>
  );
}

export function RelatedPYQPanel({ relatedPYQs = [], sourceNumbers = new Map(), onJumpToSource }) {
  return (
    <section className="panel pyq-panel" aria-labelledby="related-pyq-heading">
      <div className="result-section-heading">
        <span className="result-section-kicker">PAST EXAM QUESTIONS</span>
        <h2 id="related-pyq-heading">Related PYQs</h2>
      </div>
      {relatedPYQs.length === 0 ? (
        <p className="pyq-empty">No closely matching question was found in the indexed PYQ papers.</p>
      ) : (
        <ol className="pyq-list">
          {relatedPYQs.map((item, index) => {
            const citation = item.citation || {};
            const sourceNumber = sourceNumbers.get(citation.chunk_id);
            return (
              <li className="pyq-item" key={citation.chunk_id || index}>
                <div className="pyq-meta">
                  {citation.year && <span className="tag plain">{citation.year} exam</span>}
                  {citation.unit && <span className="tag plain">Unit {citation.unit}</span>}
                  {sourceNumber && (
                    <button
                      type="button"
                      className="pyq-source-link"
                      onClick={() => onJumpToSource?.(sourceNumber - 1)}
                    >
                      Source {sourceNumber}
                    </button>
                  )}
                </div>
                <blockquote className="pyq-question-text">{item.question}</blockquote>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

/**
 * Groups consecutive soft-wrapped prose lines within a block so PDF line breaks unwrap cleanly
 * while keeping headings, lists, and exam question cards distinct.
 */
function parseStructuredLines(lines) {
  const blocks = [];
  let proseBuffer = [];
  let activeQuestion = null;

  const flushProse = () => {
    if (proseBuffer.length === 0) return;
    blocks.push({ kind: 'prose', text: proseBuffer.join(' ') });
    proseBuffer = [];
  };

  const flushQuestion = () => {
    if (!activeQuestion) return;
    blocks.push({
      kind: 'exam_question',
      number: activeQuestion.number,
      meta: activeQuestion.meta,
      text: activeQuestion.lines.join(' '),
    });
    activeQuestion = null;
  };

  lines.forEach((rawLine) => {
    const line = rawLine.trim();
    if (!line) return;

    const unitMatch = line.match(/^(?:UNIT|MODULE)\s+([IVXLCDM\d]+)\s*[:.\-–—]?\s*(.*)$/i);
    if (unitMatch) {
      flushProse();
      flushQuestion();
      blocks.push({
        kind: 'unit_eyebrow',
        label: `Unit ${unitMatch[1].toUpperCase()}`,
        title: unitMatch[2].trim(),
      });
      return;
    }

    const topicMatch = line.match(/^Topic\s*:\s*(.+)$/i);
    if (topicMatch) {
      flushProse();
      flushQuestion();
      blocks.push({ kind: 'topic_heading', text: topicMatch[1].trim() });
      return;
    }

    const examQMatch = line.match(/^Question\s+(\d+)\s*(?:\(([^)]+)\))?\s*[:.\-]?\s*(.*)$/i);
    if (examQMatch) {
      flushProse();
      flushQuestion();
      activeQuestion = {
        number: `Question ${examQMatch[1]}`,
        meta: examQMatch[2] ? examQMatch[2].replace(/\s*,\s*/g, ' · ').trim() : '',
        lines: examQMatch[3].trim() ? [examQMatch[3].trim()] : [],
      };
      return;
    }

    const numMatch = line.match(/^(\d+)\.\s+(.+)$/);
    if (numMatch) {
      flushProse();
      flushQuestion();
      blocks.push({ kind: 'numbered', num: numMatch[1], content: numMatch[2] });
      return;
    }

    const bulletMatch = line.match(/^[-*•]\s+(.+)$/);
    if (bulletMatch) {
      flushProse();
      flushQuestion();
      blocks.push({ kind: 'bullet', content: bulletMatch[1] });
      return;
    }

    if (activeQuestion) {
      activeQuestion.lines.push(line);
    } else {
      proseBuffer.push(line);
    }
  });

  flushProse();
  flushQuestion();
  return blocks;
}

/**
 * Editorial academic answer formatter preserving identified question callouts,
 * structured lists, formulas, unwrapped prose, and hyphenated technical terms.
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

    const lines = trimmedPara
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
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
          {lines.slice(1).length > 0 &&
            renderParagraphBlock(lines.slice(1).join('\n'), `${pIdx}-body`)}
        </div>
      );
    }

    const blocks = parseStructuredLines(lines);
    const rendered = blocks.map((block, bIdx) => {
      const key = `${pIdx}-b-${bIdx}`;
      if (block.kind === 'unit_eyebrow') {
        return (
          <div key={key} className="syllabus-unit-row">
            <span className="syllabus-unit-pill">{block.label}</span>
            {block.title && <span className="syllabus-unit-title">{block.title}</span>}
          </div>
        );
      }
      if (block.kind === 'topic_heading') {
        return (
          <p key={key} className="syllabus-topic-line">
            {block.text}
          </p>
        );
      }
      if (block.kind === 'exam_question') {
        return (
          <div key={key} className="exam-question-card">
            <div className="exam-question-head">
              <span className="exam-question-num">{block.number}</span>
              {block.meta && <span className="exam-question-meta">{block.meta}</span>}
            </div>
            {block.text && <p className="exam-question-body">{renderInlineMarkdown(block.text)}</p>}
          </div>
        );
      }
      if (block.kind === 'numbered' || block.kind === 'bullet') {
        return renderListEntry(block, key);
      }
      return <p key={key}>{renderInlineMarkdown(block.text)}</p>;
    });

    return rendered.length === 1 ? (
      rendered[0]
    ) : (
      <div key={pIdx} className="solution-paragraph-group">
        {rendered}
      </div>
    );
  };

  return (
    <div className="academic-answer-container">
      {question && (
        <div className="matched-question-card" aria-label="Identified Exam Question">
          <div className="matched-question-label">Identified Syllabus Question</div>
          {question.meta && (
            <div className="question-meta-bar">
              <span className="meta-tag">{question.meta}</span>
            </div>
          )}
          <blockquote className="matched-question-text">&ldquo;{question.text}&rdquo;</blockquote>
        </div>
      )}

      <div className="answer-body">{paragraphs.map((para, pIdx) => renderParagraphBlock(para, pIdx))}</div>
    </div>
  );
}

/**
 * Editorial student query interface wired to POST /ask with two-column results & sticky Sources rail.
 */
export function StudentQueryView({ token, subjects, onAuthExpired }) {
  const [query, setQuery] = useState('');
  const [selectedSubject, setSelectedSubject] = useState('');
  const [selectedUnit, setSelectedUnit] = useState('');
  const [submittedMeta, setSubmittedMeta] = useState({ subject: '', unit: '' });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [copied, setCopied] = useState(false);
  const [activeSourceIndex, setActiveSourceIndex] = useState(null);
  const copyTimerRef = useRef(null);
  const requestAbortRef = useRef(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      requestAbortRef.current?.abort();
    };
  }, []);

  const submitQuery = async () => {
    if (!query.trim()) return;

    requestAbortRef.current?.abort();
    const controller = new AbortController();
    requestAbortRef.current = controller;

    setLoading(true);
    setError(null);
    setResult(null);
    setCopied(false);
    setActiveSourceIndex(null);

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

    setSubmittedMeta({
      subject: selectedSubject || 'All subjects',
      unit: payload.unit ? String(payload.unit) : '',
    });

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

  const handleSubmit = (e) => {
    e.preventDefault();
    submitQuery();
  };

  const handleKeyDown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && query.trim() && !loading) {
      e.preventDefault();
      submitQuery();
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

  const jumpToSource = (idx) => {
    setActiveSourceIndex(idx);
    if (typeof document !== 'undefined') {
      document.getElementById(`src-${idx + 1}`)?.scrollIntoView({
        behavior: 'smooth',
        block: 'nearest',
      });
    }
  };

  const isRefusal =
    result && (result.refused || result.answer === 'Not found in the provided sources');
  const isDirectExcerpt = Boolean(
    result && !isRefusal && result.answer?.startsWith(DIRECT_EXCERPT_PREFIX)
  );
  const relatedPYQs = result?.related_pyqs || [];
  const resultCitations = result
    ? [...(result.citations || []), ...relatedPYQs.map((item) => item.citation).filter(Boolean)]
    : [];
  const uniqueCitations = [...new Map(resultCitations.map((cit) => [cit.chunk_id, cit])).values()];
  const sourceNumbers = new Map(uniqueCitations.map((cit, index) => [cit.chunk_id, index + 1]));
  const filteredSuggestions = SUGGESTED_QUESTIONS.filter(
    (sq) => !selectedSubject || sq.subject === selectedSubject
  );

  return (
    <section aria-labelledby="query-heading">
      <div className="page-head">
        <h1 id="query-heading">Ask a course question</h1>
        <p>
          Answers use approved syllabi and lecture notes. Matching past exam questions and page-level
          source citations appear in separate sections.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="panel composer" noValidate>
        <div className="subject-row">
          <span className="label" id="subjLabel">
            Subject
          </span>
          <div className="chips" role="group" aria-labelledby="subjLabel">
            <button
              type="button"
              className="chip"
              aria-pressed={selectedSubject === ''}
              onClick={() => setSelectedSubject('')}
              disabled={loading}
            >
              All subjects
            </button>
            {subjects.map((sub) => (
              <button
                key={sub}
                type="button"
                className="chip"
                aria-pressed={selectedSubject === sub}
                onClick={() => setSelectedSubject(selectedSubject === sub ? '' : sub)}
                disabled={loading}
              >
                {sub}
              </button>
            ))}
          </div>
        </div>

        <div className="q-row">
          <div className="field">
            <div className="q-field-head">
              <label htmlFor="query-textarea">Your question</label>
              <span className="counter" aria-live="polite">
                {query.length} / {MAX_QUERY_LEN}
              </span>
            </div>
            <textarea
              id="query-textarea"
              className="textarea"
              maxLength={MAX_QUERY_LEN}
              required
              placeholder="For example: What is the Agile Manifesto and its core values?"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={loading}
            />
          </div>

          <div className="field unit-field">
            <label htmlFor="unit-input">
              Unit <span className="hint">(optional)</span>
            </label>
            <input
              id="unit-input"
              className="input"
              type="number"
              inputMode="numeric"
              min="1"
              max="99"
              placeholder="e.g. 1"
              value={selectedUnit}
              onChange={(e) => setSelectedUnit(e.target.value)}
              disabled={loading}
            />
          </div>
        </div>

        <div className="suggest">
          <span className="label">Suggested questions</span>
          <div className="suggest-list">
            {filteredSuggestions.map((sq, i) => (
              <button
                key={i}
                type="button"
                className="suggest-item"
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

        <div className="composer-actions">
          <span className="kbd-hint">
            <kbd>Ctrl</kbd> + <kbd>Enter</kbd> to ask
          </span>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading || !query.trim()}
          >
            {loading ? (
              <>
                <span className="spinner" aria-hidden="true" />
                Searching sources
              </>
            ) : (
              'Ask question'
            )}
          </button>
        </div>
      </form>

      <section id="resultArea" aria-live="polite" aria-busy={loading}>
        {error && (
          <div className="results results-single">
            <div className="alert alert-error" role="alert">
              <strong>Query Error:</strong> {error}
            </div>
          </div>
        )}

        {loading && (
          <div className="results">
            <div className="panel answer">
              <div className="skeleton">
                <div className="sk" style={{ width: '40%', height: '22px' }} />
                <div className="sk" style={{ width: '95%' }} />
                <div className="sk" style={{ width: '88%' }} />
                <div className="sk" style={{ width: '92%' }} />
                <div className="sk" style={{ width: '60%' }} />
              </div>
            </div>
            <div className="sources">
              <div className="source">
                <div className="skeleton">
                  <div className="sk" style={{ width: '70%' }} />
                  <div className="sk" style={{ width: '90%' }} />
                </div>
              </div>
            </div>
          </div>
        )}

        {!loading && !error && !result && (
          <div className="empty">
            <h2>No questions yet</h2>
            <p>Your answer and its sources will appear here.</p>
          </div>
        )}

        {result && !loading && (
          <>
            {isRefusal ? (
              <div className="results results-stacked">
                <article className="panel refusal-card" role="alert">
                  <div className="answer-meta">
                    <span className="tag plain">{submittedMeta.subject}</span>
                    {submittedMeta.unit && <span className="tag plain">Unit {submittedMeta.unit}</span>}
                    <span className="tag tag-refusal">Refused</span>
                  </div>
                  <div className="result-section-heading">
                    <span className="result-section-kicker">QUESTION &amp; ANSWER</span>
                    <h2>{result.query || query}</h2>
                  </div>
                  <p className="refusal-title">Not found in the provided sources</p>
                  <p className="refusal-subtext">
                    The indexed syllabus, notes, and past papers did not give a supported answer.
                  </p>
                </article>
                <RelatedPYQPanel
                  relatedPYQs={relatedPYQs}
                  sourceNumbers={sourceNumbers}
                  onJumpToSource={jumpToSource}
                />
                <CitationList
                  citations={uniqueCitations}
                  activeSourceIndex={activeSourceIndex}
                  onHoverSource={setActiveSourceIndex}
                />
              </div>
            ) : (
              <div className="results results-stacked">
                <article className="panel answer" aria-labelledby="answer-heading">
                  <div className="answer-top-row">
                    <div className="answer-meta">
                      <span className="tag">{submittedMeta.subject}</span>
                      {submittedMeta.unit && (
                        <span className="tag plain">Unit {submittedMeta.unit}</span>
                      )}
                      <span className={`tag ${isDirectExcerpt ? 'plain' : ''}`}>
                        {isDirectExcerpt ? 'Direct source excerpt' : 'Source-grounded answer'}
                      </span>
                      {result.citations && result.citations.length > 0 && (
                        <span className="tag plain">
                          {result.citations.length}{' '}
                          {result.citations.length === 1 ? 'source' : 'sources'}
                        </span>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={handleCopyAnswer}
                      className="btn btn-ghost copy-answer-btn"
                      title="Copy answer to clipboard"
                    >
                      {copied ? '✓ Copied' : 'Copy answer'}
                    </button>
                  </div>

                  <div className="result-section-heading">
                    <span className="result-section-kicker">QUESTION &amp; ANSWER</span>
                    <h2 id="answer-heading">{result.query || query}</h2>
                  </div>

                  {isDirectExcerpt && (
                    <p className="excerpt-notice">
                      Offline demo mode: this is retrieved source text, not an AI-generated answer.
                    </p>
                  )}
                  <FormattedAnswer text={result.answer} />
                </article>

                <RelatedPYQPanel
                  relatedPYQs={relatedPYQs}
                  sourceNumbers={sourceNumbers}
                  onJumpToSource={jumpToSource}
                />
                <CitationList
                  citations={uniqueCitations}
                  activeSourceIndex={activeSourceIndex}
                  onHoverSource={setActiveSourceIndex}
                />
              </div>
            )}
          </>
        )}
      </section>
    </section>
  );
}
