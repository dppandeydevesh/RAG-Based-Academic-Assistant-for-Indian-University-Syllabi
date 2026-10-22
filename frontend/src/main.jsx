import React from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

function App() {
  return (
    <main>
      <p className="eyebrow">GLA UNIVERSITY · GROUP G62</p>
      <h1>Academic Assistant</h1>
      <p className="intro">Answers grounded in your course material.</p>
      <section aria-labelledby="stage">
        <p className="badge">DEVELOPMENT SCAFFOLD</p>
        <h2 id="stage">Start with the sources</h2>
        <p>The first milestone prepares PDF and DOCX documents for retrieval, with unit tags and page provenance.</p>
        <p>Run the local ingestion demo from the repository:</p>
        <pre><code>make ingest-sample</code></pre>
        <p className="note">Chat, sign-in, source citations, and faculty upload will be connected in the next milestones. This screen does not answer questions.</p>
      </section>
      <footer>B.Tech CSE major project · Target submission: 30 November 2026</footer>
    </main>
  );
}

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);

