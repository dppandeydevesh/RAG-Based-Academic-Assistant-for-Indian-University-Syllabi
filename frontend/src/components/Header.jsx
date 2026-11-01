import React from 'react';

/**
 * Application header with branding, user session indicator, role badge, tab switcher, and logout.
 */
export function Header({ session, onLogout, activeTab, onTabChange }) {
  return (
    <header className="app-header">
      <div className="branding">
        <p className="eyebrow">GLA UNIVERSITY · GROUP G62 · B.TECH CSE</p>
        <h1>Academic Assistant</h1>
        <p className="intro">Syllabus-grounded answers with exact provenance citations.</p>
      </div>

      {session ? (
        <div className="session-bar">
          <div className="user-info">
            <span className="user-greeting">
              Signed in as <strong>{session.username}</strong>
            </span>
            <span className={`role-badge ${session.role === 'admin' ? 'role-admin' : 'role-student'}`}>
              {session.role === 'admin' ? 'Faculty / Admin' : 'Student'}
            </span>
          </div>

          <div className="session-actions">
            {session.role === 'admin' && (
              <nav className="tab-nav" role="tablist" aria-label="Faculty Navigation">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'query'}
                  className={`tab-button ${activeTab === 'query' ? 'active' : ''}`}
                  onClick={() => onTabChange('query')}
                >
                  🔍 Ask Questions
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'upload'}
                  className={`tab-button ${activeTab === 'upload' ? 'active' : ''}`}
                  onClick={() => onTabChange('upload')}
                >
                  📤 Upload Documents
                </button>
              </nav>
            )}

            <button type="button" onClick={onLogout} className="button button-secondary button-small">
              Log Out
            </button>
          </div>
        </div>
      ) : (
        <div className="status-banner">
          <span className="badge">AUTHENTICATED ACCESS ONLY</span>
          <span className="status-text">Sign in to search course materials or manage syllabus documents.</span>
        </div>
      )}
    </header>
  );
}
