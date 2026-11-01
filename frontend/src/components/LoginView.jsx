import React, { useState } from 'react';

/**
 * Sign-in component for students and faculty/admin.
 * Plaintext passwords are submitted via JSON over HTTPS/loopback and never persisted locally.
 */
export function LoginView({ onLogin, loading, error }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    onLogin({ username: username.trim(), password });
  };

  return (
    <section className="card login-card" aria-labelledby="login-heading">
      <p className="eyebrow">AUTHENTICATION</p>
      <h2 id="login-heading">Sign In to Academic Assistant</h2>
      <p className="intro-text">
        Enter your local account credentials to access syllabus-grounded search and administration.
      </p>

      {error && (
        <div className="alert alert-error" role="alert" aria-live="assertive">
          <strong>Authentication Error:</strong> {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="form">
        <div className="form-group">
          <label htmlFor="username">Username</label>
          <input
            id="username"
            type="text"
            required
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            disabled={loading}
            placeholder="e.g. student1 or faculty1"
          />
        </div>

        <div className="form-group">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={loading}
            placeholder="Account password"
          />
        </div>

        <button type="submit" className="button button-primary" disabled={loading || !username.trim() || !password}>
          {loading ? 'Authenticating...' : 'Sign In'}
        </button>
      </form>

      <aside className="note-card">
        <p className="badge">ACADEMIC VIVA &amp; SECURITY NOTE</p>
        <p>
          User accounts are provisioned via the local CLI: <code>academic-auth create-user</code>. Passwords use memory-hard
          Argon2id hashes in SQLite; JWT access tokens are held in <code>sessionStorage</code> only and cleared on logout.
        </p>
      </aside>
    </section>
  );
}
