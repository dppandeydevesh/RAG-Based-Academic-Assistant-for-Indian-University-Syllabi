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
const { StudentQueryView, FormattedAnswer, parseAcademicAnswer } = await vite.ssrLoadModule(
  '/src/components/StudentQueryView.jsx'
);
const { App } = await vite.ssrLoadModule('/src/App.jsx');

const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));

test('citations render the provenance contract without requiring retrieval scores', () => {
  const html = render(CitationList, { citations: [{
    source_file: '<notes>.docx', unit: null, page: 2,
    page_kind: 'docx_logical', snippet: '<script>untrusted source</script>',
  }] });
  assert.match(html, /Logical page 2/);
  assert.match(html, /not verified physical page/);
  assert.match(html, /Unit not assigned/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>|RRF Score|Dense Score|BM25 Score|Section Break/);
});

test('admin upload selects an available subject for the upload form', () => {
  const html = render(AdminUploadView, {
    token: 'test', subjects: ['Database Management Systems'], onAuthExpired() {},
  });
  assert.match(html, /value="Database Management Systems" selected=""/);
  assert.match(html, /<button[^>]*disabled=""/); // A file is still required.
});

test('admin upload clearly reports subjects unavailable', () => {
  const html = render(AdminUploadView, { token: 'test', subjects: [], onAuthExpired() {} });
  assert.match(html, /No subjects available/);
  assert.match(html, /<select[^>]*disabled=""/);
});

test('student navigation omits faculty upload controls', () => {
  const html = render(Header, { session: { username: 'student', role: 'student' } });
  assert.doesNotMatch(html, /Upload Documents/);
  assert.match(html, /Log Out/);
});

test('FormattedAnswer preserves hyphenated technical words without phantom colons', () => {
  const html = render(FormattedAnswer, {
    text: '1. McCulloch-Pitts neuron model\n2. **Sigmoid Activation:** smooth curve\n- Feedback-driven loop',
  });
  assert.match(html, /McCulloch-Pitts neuron model/);
  assert.doesNotMatch(html, /McCulloch:\s/);
  assert.match(html, /Sigmoid Activation:/);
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

test('StudentQueryView renders all approved subject pills including Cryptography suggestions', () => {
  const html = render(StudentQueryView, {
    token: 'tok',
    subjects: ['Soft Computing', 'Agile Software Development', 'Industrial Management', 'Cryptography'],
    onAuthExpired() {},
  });
  assert.match(html, /Cryptography/);
  assert.match(html, /Diffie-Hellman/);
});

test('LoginView renders accessible sign-in form and error banner', () => {
  const html = render(LoginView, {
    onLogin() {},
    loading: false,
    error: 'Invalid username or password.',
  });
  assert.match(html, /Sign In to Academic Assistant/);
  assert.match(html, /Invalid username or password\./);
});

test('App renders semantic landmark order with header and footer outside main', () => {
  const html = render(App, {});
  assert.match(html, /<header[^>]*>[\s\S]*<\/header>\s*<main>[\s\S]*<\/main>\s*<footer[^>]*>/);
});
