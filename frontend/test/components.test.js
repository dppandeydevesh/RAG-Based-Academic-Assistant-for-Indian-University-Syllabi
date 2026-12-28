import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

// Load the actual JSX without adding a browser or a second React installation.
const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
});
after(() => vite.close());
const { CitationList } = await vite.ssrLoadModule('/src/components/CitationList.jsx');
const { AdminUploadView } = await vite.ssrLoadModule('/src/components/AdminUploadView.jsx');
const { Header } = await vite.ssrLoadModule('/src/components/Header.jsx');
const { LoginView } = await vite.ssrLoadModule('/src/components/LoginView.jsx');
const {
  StudentQueryView,
  FormattedAnswer,
  parseAcademicAnswer,
  RelatedPYQPanel,
} = await vite.ssrLoadModule('/src/components/StudentQueryView.jsx');
const { App } = await vite.ssrLoadModule('/src/App.jsx');

const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));

test('citations render the provenance contract without requiring retrieval scores', () => {
  const html = render(CitationList, {
    citations: [
      {
        source_file: '<notes>.docx',
        unit: null,
        page: 2,
        page_kind: 'docx_logical',
        snippet: '<script>untrusted source</script>',
      },
    ],
  });
  assert.match(html, /Logical page 2/);
  assert.match(html, /not verified physical page/);
  assert.match(html, /Unit not assigned/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /id="src-1"/);
  assert.doesNotMatch(html, /<script>|RRF Score|Dense Score|BM25 Score|Section Break/i);
});

test('empty citation block explains that no source was used', () => {
  const html = render(CitationList, { citations: [] });
  assert.match(html, /Source citations \(0\)/);
  assert.match(html, /No verifiable source passage was used/);
});

test('source citations identify document type and exam year', () => {
  const html = render(CitationList, {
    citations: [
      {
        chunk_id: 'pyq-1',
        source_file: 'soft-computing-2025.pdf',
        doc_type: 'pyq',
        year: 2025,
        unit: 2,
        page: 7,
        page_kind: 'pdf_page',
        snippet: 'Question 7: Explain the neuron model.',
      },
    ],
  });
  assert.match(html, /Source citations \(1\)/);
  assert.match(html, /Previous-year paper/);
  assert.match(html, /2025/);
  assert.match(html, /Page 7 \(physical PDF\)/);
});

test('related PYQ panel is visually separate and has an explicit empty state', () => {
  const emptyHtml = render(RelatedPYQPanel, { relatedPYQs: [] });
  assert.match(emptyHtml, /Related PYQs/);
  assert.match(emptyHtml, /No closely matching question was found/);

  const html = render(RelatedPYQPanel, {
    relatedPYQs: [
      {
        question: 'Question 7: Explain the neuron model.',
        citation: { chunk_id: 'pyq-1', year: 2025, unit: 2 },
      },
    ],
    sourceNumbers: new Map([['pyq-1', 1]]),
  });
  assert.match(html, /PAST EXAM QUESTIONS/);
  assert.match(html, /Question 7: Explain the neuron model\./);
  assert.match(html, /2025 exam/);
  assert.match(html, /Source 1/);
});

test('admin upload selects an available subject for the upload form', () => {
  const html = render(AdminUploadView, {
    token: 'test',
    subjects: ['Database Management Systems'],
    onAuthExpired() {},
  });
  assert.match(html, /value="Database Management Systems" selected=""/);
  assert.match(html, /<button[^>]*disabled=""/); // A file is still required.
  assert.doesNotMatch(html, /G62|Admin Only/);
});

test('admin upload clearly reports subjects unavailable', () => {
  const html = render(AdminUploadView, {
    token: 'test',
    subjects: [],
    onAuthExpired() {},
  });
  assert.match(html, /No subjects available/);
  assert.match(html, /<select[^>]*disabled=""/);
});

test('student navigation omits faculty upload controls', () => {
  const html = render(Header, { session: { username: 'student', role: 'student' } });
  assert.doesNotMatch(html, /Upload Documents|G62/);
  assert.match(html, /Log Out/);
});

test('FormattedAnswer preserves hyphenated technical words, strips excerpt banner prefix, and structures Question cards', () => {
  const html = render(FormattedAnswer, {
    text: 'Offline source excerpt (no generated answer):\n\nUNIT I: Neural Systems\nQuestion 2 (4 Marks, CO3):\n1. McCulloch-Pitts neuron model\n- Feedback-driven loop',
  });
  assert.match(html, /McCulloch-Pitts neuron model/);
  assert.doesNotMatch(html, /McCulloch:\s/);
  assert.doesNotMatch(html, /Offline source excerpt|EXAM TOPIC/);
  assert.match(html, /Question 2/);
  assert.match(html, /4 Marks · CO3/);
  assert.match(html, /Feedback-driven loop/);
});

test('parseAcademicAnswer retains nested headings inside grounded answer body', () => {
  const parsed = parseAcademicAnswer(
    '### Identified Syllabus Question\nWhat is AES?\n### Grounded Academic Answer\nBlock cipher overview.\n#### Key Schedule\nUses round keys.'
  );
  assert.equal(parsed.question?.text, 'What is AES?');
  assert.match(parsed.answer, /Block cipher overview/);
  assert.match(parsed.answer, /Key Schedule/);
  assert.match(parsed.answer, /Uses round keys/);
});

test('StudentQueryView renders all approved subject chips including Cryptography suggestions', () => {
  const html = render(StudentQueryView, {
    token: 'tok',
    subjects: ['Soft Computing', 'Agile Software Development', 'Industrial Management', 'Cryptography'],
    onAuthExpired() {},
  });
  assert.match(html, /Cryptography/);
  assert.match(html, /Diffie-Hellman/);
  assert.match(html, /No questions yet/);
  assert.doesNotMatch(html, /G62/);
});

test('LoginView renders editorial sign-in form cleanly without internal group or demo strings', () => {
  const html = render(LoginView, {
    onLogin() {},
    loading: false,
    error: 'Invalid username or password.',
  });
  assert.match(html, /Answers you can trace to the syllabus\./);
  assert.match(html, /Invalid username or password\./);
  assert.match(html, /aria-controls="password"/);
  assert.doesNotMatch(html, /G62|student1 or faculty1|Major Project/);
});

test('App renders clean footer and semantic landmarks when authenticated', () => {
  const html = render(App, {
    initialSession: { token: 'tok', role: 'student', username: 'student1' },
  });
  assert.match(html, /<header[^>]*>[\s\S]*<\/header>\s*<main[^>]*>[\s\S]*<\/main>\s*<footer[^>]*>/);
  assert.doesNotMatch(html, /Group G62|Target Submission|Major Project/);
});

test('LoginView explains a waking server without showing an error', () => {
  const html = render(LoginView, { onLogin: () => {}, loading: true, wakingUp: true });
  assert.match(html, /The server is waking up/);
  assert.match(html, /signed in automatically/);
  assert.doesNotMatch(html, /alert-error/);
  assert.doesNotMatch(render(LoginView, { onLogin: () => {} }), /waking up/);
});
