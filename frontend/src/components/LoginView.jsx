import React, { useState } from 'react';

/**
 * Editorial split sign-in screen for students and faculty.
 * Passwords are submitted via JSON to POST /auth/login and never persisted locally.
 */
export function LoginView({ onLogin, loading, error, authNotice, wakingUp = false }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    onLogin({ username: username.trim(), password });
  };

  return (
    <main id="loginView" className="login">
      <section className="login-aside" aria-label="About Academic Assistant">
        <div className="brand">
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
        </div>

        <div className="login-hero">
          <h1>Answers you can trace to the syllabus.</h1>
          <p>
            Search approved course syllabi, lecture notes, and past examination papers with verified
            document, unit, and page provenance.
          </p>

          <div className="provenance" aria-hidden="true">
            <q>
              The Diffie-Hellman protocol lets two parties{' '}
              <mark>agree on a shared secret over an insecure channel</mark> without ever
              transmitting the secret itself.
            </q>
            <cite>
              <b>Cryptography</b>
              <span>Unit 2</span>
              <span>Lecture notes, p. 14</span>
            </cite>
          </div>
        </div>

        <p className="login-foot">
          Citation-grounded answers verified strictly against course materials.
        </p>
      </section>

      <section className="login-main">
        <div className="login-card">
          <h2>Sign in</h2>
          <p className="lead">Use your university account to continue.</p>

          <form onSubmit={handleSubmit} className="login-form" noValidate>
            {authNotice && (
              <div className="alert alert-warning" role="alert">
                {authNotice}
              </div>
            )}

            {wakingUp && (
              <div className="alert alert-warning" role="status">
                {loading
                  ? 'The server is waking up. This can take about a minute. Keep this page open and you will be signed in automatically.'
                  : 'The server is waking up. This can take about a minute. You can sign in now and wait.'}
              </div>
            )}

            {error && (
              <div className="alert alert-error" role="alert" aria-live="assertive">
                {error}
              </div>
            )}

            <div className="field">
              <label htmlFor="username">Username</label>
              <input
                className="input"
                id="username"
                name="username"
                type="text"
                required
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                disabled={loading}
                placeholder="Enter your username"
              />
            </div>

            <div className="field">
              <label htmlFor="password">Password</label>
              <div className="pw-wrap">
                <input
                  className="input"
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={loading}
                  placeholder="Enter your password"
                />
                <button
                  type="button"
                  className="pw-toggle"
                  aria-controls="password"
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((prev) => !prev)}
                  disabled={loading}
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary btn-block"
              disabled={loading || !username.trim() || !password}
            >
              {loading ? (
                <>
                  <span className="spinner" aria-hidden="true" />
                  Signing in
                </>
              ) : (
                'Sign in'
              )}
            </button>
          </form>

          <p className="login-note">Need an account? Contact your faculty administrator.</p>
        </div>
      </section>
    </main>
  );
}
