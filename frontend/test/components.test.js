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
