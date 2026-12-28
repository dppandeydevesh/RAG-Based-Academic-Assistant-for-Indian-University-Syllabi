import React, { useState, useEffect, useCallback } from 'react';
import { getSubjects, login, retryWhileWaking, ApiError } from './api.js';
import { getSession, saveSession, clearSession } from './session.js';
import { Header } from './components/Header.jsx';
import { LoginView } from './components/LoginView.jsx';
import { StudentQueryView } from './components/StudentQueryView.jsx';
import { AdminUploadView } from './components/AdminUploadView.jsx';

export function App({ initialSession } = {}) {
  const [session, setSession] = useState(() => initialSession ?? getSession());
  const [activeTab, setActiveTab] = useState('query'); // 'query' | 'upload'
  const [subjects, setSubjects] = useState([]);
  const [subjectsLoading, setSubjectsLoading] = useState(false);
  const [subjectsError, setSubjectsError] = useState(null);
  const [subjectsWaking, setSubjectsWaking] = useState(false);
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginWaking, setLoginWaking] = useState(false);
  const [loginError, setLoginError] = useState(null);
  const [authNotice, setAuthNotice] = useState(null);

  const loadSubjects = useCallback(async (signal) => {
    setSubjectsLoading(true);
    setSubjectsError(null);
    try {
      const data = await retryWhileWaking(() => getSubjects({ signal }), {
        signal,
        onWaking: () => setSubjectsWaking(true),
      });
      setSubjects(data.subjects || []);
    } catch (err) {
      if (err?.name === 'AbortError') return;
      setSubjectsError(err.message || 'Failed to load configured subjects.');
    } finally {
      if (!signal?.aborted) {
        setSubjectsLoading(false);
        setSubjectsWaking(false);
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
      const res = await retryWhileWaking(() => login(username, password), {
        onWaking: () => setLoginWaking(true),
      });
      const newSession = {
        token: res.access_token,
        role: res.role,
        username,
        expires_in: res.expires_in,
      };
      saveSession(newSession);
      setSession(newSession);
      setActiveTab(newSession.role === 'admin' ? 'upload' : 'query');
    } catch (err) {
      if (err instanceof ApiError) {
        setLoginError(err.detail || err.message || 'Invalid username or password.');
      } else {
        setLoginError('Sign-in failed unexpectedly. Please refresh the page and try again.');
      }
    } finally {
      setLoginLoading(false);
      setLoginWaking(false);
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

  if (!session) {
    return (
      <div className="app-shell">
        <LoginView
          onLogin={handleLogin}
          loading={loginLoading}
          wakingUp={loginWaking || subjectsWaking}
          error={loginError}
          authNotice={authNotice}
        />
      </div>
    );
  }

  return (
    <div id="top" className="app-shell">
      <Header
        session={session}
        onLogout={handleLogout}
        activeTab={activeTab}
        onTabChange={setActiveTab}
      />

      <main className="app">
        <div className="container">
          {authNotice && (
            <div className="alert alert-warning top-alert" role="alert">
              {authNotice}
            </div>
          )}

          {subjectsLoading && (
            <p className="subjects-status" role="status">
              {subjectsWaking
                ? 'The server is waking up. This can take about a minute.'
                : 'Loading course subjects...'}
            </p>
          )}

          {subjectsError && (
            <div className="alert alert-error subjects-alert" role="alert">
              <span>{subjectsError}</span>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => loadSubjects()}
                disabled={subjectsLoading}
              >
                {subjectsLoading ? 'Retrying...' : 'Retry'}
              </button>
            </div>
          )}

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
        </div>
      </main>

      <footer className="footer">
        <div className="footer-inner">
          <span>Academic Assistant · GLA University</span>
          <span>
            Answers use only supplied course sources. Verify cited passages before relying on an
            answer.
          </span>
        </div>
      </footer>
    </div>
  );
}
