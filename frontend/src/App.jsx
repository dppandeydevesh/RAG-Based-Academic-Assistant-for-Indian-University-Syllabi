import React, { useState, useEffect, useCallback } from 'react';
import { getSubjects, login, ApiError } from './api.js';
import { getSession, saveSession, clearSession } from './session.js';
import { Header } from './components/Header.jsx';
import { LoginView } from './components/LoginView.jsx';
import { StudentQueryView } from './components/StudentQueryView.jsx';
import { AdminUploadView } from './components/AdminUploadView.jsx';

export function App() {
  const [session, setSession] = useState(() => getSession());
  const [activeTab, setActiveTab] = useState('query'); // 'query' | 'upload'
  const [subjects, setSubjects] = useState([]);
  const [subjectsLoading, setSubjectsLoading] = useState(false);
  const [subjectsError, setSubjectsError] = useState(null);
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState(null);
  const [authNotice, setAuthNotice] = useState(null);

  const loadSubjects = useCallback(async (signal) => {
    setSubjectsLoading(true);
    setSubjectsError(null);
    try {
      const data = await getSubjects({ signal });
      setSubjects(data.subjects || []);
    } catch (err) {
      if (err?.name === 'AbortError') return;
      setSubjectsError(err.message || 'Failed to load configured subjects.');
    } finally {
      if (!signal?.aborted) {
        setSubjectsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadSubjects(controller.signal);
    return () => controller.abort();
  }, [loadSubjects]);

  const handleLogin = async ({ username, password }) => {
    setLoginLoading(true);
    setLoginError(null);
    setAuthNotice(null);
    try {
      const res = await login(username, password);
      const newSession = {
        token: res.access_token,
        role: res.role,
        username,
        expires_in: res.expires_in,
      };
      saveSession(newSession);
      setSession(newSession);
      // Default admin to upload tab or query tab
      if (newSession.role === 'admin') {
        setActiveTab('upload');
      } else {
        setActiveTab('query');
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setLoginError(err.detail || err.message || 'Invalid username or password.');
      } else {
        setLoginError('Could not connect to authentication service.');
      }
    } finally {
      setLoginLoading(false);
    }
  };

  const handleLogout = () => {
    clearSession();
    setSession(null);
    setActiveTab('query');
    setAuthNotice(null);
  };

  const handleAuthExpired = (message, expiredToken) => {
    if (expiredToken && session?.token && expiredToken !== session.token) {
      return;
    }
    clearSession();
    setSession(null);
    setActiveTab('query');
    setAuthNotice(message || 'Your session has expired. Please sign in again.');
  };

  return (
    <div className="app-container">
      <Header
        session={session}
        onLogout={handleLogout}
        activeTab={activeTab}
        onTabChange={setActiveTab}
      />

      <main>
        {authNotice && (
          <div className="alert alert-warning" role="alert">
            {authNotice}
          </div>
        )}

        {subjectsLoading && <p role="status">Loading course subjects...</p>}

        {subjectsError && (
          <div className="alert alert-error subjects-alert" role="alert">
            <span>{subjectsError}</span>
            <button
              type="button"
              className="button button-small button-secondary"
              onClick={() => loadSubjects()}
              disabled={subjectsLoading}
            >
              {subjectsLoading ? 'Retrying...' : 'Retry'}
            </button>
          </div>
        )}

        {!session ? (
          <LoginView onLogin={handleLogin} loading={loginLoading} error={loginError} />
        ) : (
          <>
            {session.role === 'admin' && activeTab === 'upload' ? (
              <AdminUploadView
                token={session.token}
                subjects={subjects}
                onAuthExpired={handleAuthExpired}
              />
            ) : (
              <StudentQueryView
                token={session.token}
                subjects={subjects}
                onAuthExpired={handleAuthExpired}
              />
            )}
          </>
        )}
      </main>

      <footer className="app-footer">
        <p>
          GLA University B.Tech Major Project · Target Submission: 30 November 2026.
          <br />
          Answers use the supplied course sources. Check the cited passages before relying on an answer.
        </p>
      </footer>
    </div>
  );
}
