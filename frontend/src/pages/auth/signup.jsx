import React, { useState } from "react";
import ReactDOM from "react-dom/client";
import { AuthCard } from "../../components/AuthCard.jsx";

/** Asks for an email address. The link sent there opens invite.jsx, which makes the account. */
function Signup() {
  const [error, setError] = useState("");
  const [sent, setSent]   = useState("");
  const [busy, setBusy]   = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    try {
      const res = await fetch("/api/auth/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: new FormData(e.target).get("email").trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) setSent(data.message);
      else if (res.status === 429) setError("Too many attempts. Please try again in an hour.");
      else setError(data.detail || "Something went wrong. Please try again.");
    } catch {
      setError("Network error — please try again");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Create your account" subtitle={sent ? null : "We send you a link to get started"}>
      {error && <div className="auth-msg auth-msg-error" role="alert">{error}</div>}
      {sent ? <div className="auth-msg auth-msg-success" role="status">{sent}</div> : (
        <form onSubmit={handleSubmit}>
          <div className="auth-field">
            <label className="auth-label" htmlFor="email">Email</label>
            <input className="auth-input" id="email" name="email" type="email"
              autoComplete="email" autoFocus required placeholder="you@example.com"/>
          </div>
          <button className="auth-btn" type="submit" disabled={busy}>
            {busy ? <><span className="auth-spinner"/>Sending…</> : "Send me a link"}
          </button>
        </form>
      )}
      <p className="auth-link">Already have an account? <a href="/login">Sign in</a></p>
    </AuthCard>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode><Signup /></React.StrictMode>
);
