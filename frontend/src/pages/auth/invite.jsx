import React, { useState, useEffect } from "react";
import ReactDOM from "react-dom/client";
import { AuthCard } from "../../components/AuthCard.jsx";

/** Where someone goes with an invite or sign-up link that is used. */
const target = d => d.graph_id ? `/canvas#graph-${d.graph_id}` : "/";

/** Opens an invite to a flow, or the link sent to someone who signs up. */
function Invite() {
  const token = new URLSearchParams(window.location.search).get("token") || "";
  const [invite, setInvite] = useState(null);
  const [error, setError]   = useState("");
  const [busy, setBusy]     = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetch(`/api/invite/accept?token=${encodeURIComponent(token)}`)
      .then(r => r.json().then(d => ({ ok: r.ok, d })))
      .then(({ ok, d }) => {
        if (cancelled) return;
        if (!ok) setError(d.detail || "This link is not valid, has expired or was used already");
        else if (d.logged_in) window.location.href = target(d);
        else setInvite(d);
      })
      .catch(() => { if (!cancelled) setError("Network error — please try again"); });
    return () => { cancelled = true; };
  }, [token]);

  async function handleSignup(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    const fd = new FormData(e.target);
    try {
      const res = await fetch("/api/invite/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, username: fd.get("username").trim(), password: fd.get("password") }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) { window.location.href = target(data); return; }
      setError(res.status === 429 ? "Too many attempts. Please try again in a minute."
        : data.detail || "Something went wrong. Please try again.");
    } catch {
      setError("Network error — please try again");
    }
    setBusy(false);
  }

  const flow = invite?.graph_name;
  return (
    <AuthCard
      title={!invite ? (error ? "This link does not work" : "One moment…")
        : invite.needs_signup ? "Create your account" : "You already have an account"}
      subtitle={!invite ? null
        : flow ? <>You were given access to <strong>{flow}</strong> as <span className="auth-role-badge">{invite.role}</span></>
        : invite.needs_signup ? "Choose a username and password" : null}
    >
      {error && <div className="auth-msg auth-msg-error" role="alert">{error}</div>}

      {invite?.needs_signup && (
        <form onSubmit={handleSignup}>
          <div className="auth-field">
            <label className="auth-label" htmlFor="email">Email</label>
            <input className="auth-input" id="email" type="email" value={invite.email} readOnly/>
          </div>
          <div className="auth-field">
            <label className="auth-label" htmlFor="username">Username</label>
            <input className="auth-input" id="username" name="username" type="text"
              required autoFocus autoComplete="username" autoCapitalize="none"/>
            <p className="auth-hint">Lowercase letters, numbers, dots, hyphens and underscores</p>
          </div>
          <div className="auth-field">
            <label className="auth-label" htmlFor="password">Password</label>
            <input className="auth-input" id="password" name="password" type="password"
              placeholder="At least 8 characters" minLength={8} required autoComplete="new-password"/>
          </div>
          <button className="auth-btn" type="submit" disabled={busy}>
            {busy ? <><span className="auth-spinner"/>Creating account…</> : "Create account"}
          </button>
        </form>
      )}
      {invite && !invite.needs_signup && (
        <a className="auth-btn" style={{ display: "block", textDecoration: "none", textAlign: "center" }}
          href={`/login?next=${encodeURIComponent(target(invite))}`}>Sign in</a>
      )}
      {!invite && error && <p className="auth-link"><a href="/login">Go to sign in</a></p>}
    </AuthCard>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode><Invite /></React.StrictMode>
);
