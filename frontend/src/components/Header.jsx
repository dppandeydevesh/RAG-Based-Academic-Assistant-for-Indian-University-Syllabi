import React from 'react';

/**
 * Editorial top navigation bar with branding, user session chip, faculty tab switcher, and logout.
 */
export function Header({ session, onLogout, activeTab, onTabChange }) {
  const initial = session?.username ? session.username.trim().charAt(0).toUpperCase() : 'U';

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <a
          className="brand"
          href="#top"
          aria-label="Academic Assistant home"
          onClick={(e) => {
            if (onTabChange) {
              e.preventDefault();
              onTabChange('query');
            }
          }}
        >
          <span className="brand-mark" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="#fff"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v15H5.5A1.5 1.5 0 0 0 4 20.5v-15Z" />
              <path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v15h5.5a1.5 1.5 0 0 1 1.5 1.5v-15Z" />
            </svg>
          </span>
          <span className="brand-text">
            <span className="brand-name">Academic Assistant</span>
            <span className="brand-sub">GLA University</span>
          </span>
        </a>

        {session && (
          <div className="user">
            {session.role === 'admin' && (
              <nav className="tab-nav" aria-label="Faculty Navigation">
                <button
                  type="button"
                  aria-pressed={activeTab === 'query'}
                  className={`tab-button ${activeTab === 'query' ? 'active' : ''}`}
                  onClick={() => onTabChange('query')}
                >
                  Ask Questions
                </button>
                <button
                  type="button"
                  aria-pressed={activeTab === 'upload'}
                  className={`tab-button ${activeTab === 'upload' ? 'active' : ''}`}
                  onClick={() => onTabChange('upload')}
                >
                  Upload Documents
                </button>
              </nav>
            )}

            <div className="user-chip">
              <span className="avatar" aria-hidden="true">
                {initial}
              </span>
              <span className="user-name">{session.username}</span>
              <span className={`role ${session.role === 'admin' ? 'faculty' : ''}`}>
                {session.role === 'admin' ? 'Faculty' : 'Student'}
              </span>
            </div>

            <button type="button" onClick={onLogout} className="btn btn-ghost">
              Log Out
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
