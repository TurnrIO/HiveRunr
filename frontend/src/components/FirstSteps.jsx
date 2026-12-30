import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client.js";

const step = (key, title, text, action) => ({ key, title, text, action });

/**
 * Checklist for a new install, shown on the Dashboard to those who can do these
 * things. Steps are ticked by what is really there; it goes away when all are
 * done. `progress` changes when a run or flow was added, to look again.
 */
export function FirstSteps({ progress, showToast }) {
  const [state, setState] = useState(null);

  useEffect(() => {
    let stale = false;
    api("GET", "/api/first-steps")
      .then(s => { if (!stale) setState(s); })
      .catch(() => { /* a hint, never in the way of the page */ });
    return () => { stale = true; };
  }, [progress]);

  if (!state?.show) return null;

  async function hide() {
    try { await api("POST", "/api/first-steps/hide"); setState({ show: false }); }
    catch (e) { showToast(e.message, "error"); }
  }

  const { done, example_id: example } = state;
  const steps = [
    example
      ? step("run", "Run an example", "Open it and press ▶ Run. You see each step as it happens.",
          <a className="btn btn-ghost btn-sm" href={`/canvas#graph-${example}`}>Open the example</a>)
      : step("run", "Run a flow", "Start with a template, open it and press ▶ Run.",
          <Link className="btn btn-ghost btn-sm" to="/templates">See templates</Link>),
    step("flow", "Build your own flow", "Start from a template, or connect steps yourself.",
      <a className="btn btn-ghost btn-sm" href="/canvas">New flow</a>),
    step("credential", "Add a credential", "A login or key for a service such as Slack or a database. Steps use it by name.",
      <Link className="btn btn-ghost btn-sm" to="/credentials">Credentials</Link>),
    step("email", "Set up email", "To hear about failed runs and to reset a forgotten password. The System page says what to set.",
      <Link className="btn btn-ghost btn-sm" to="/system">System</Link>),
  ].filter(s => s.key in done);
  const count = steps.filter(s => done[s.key]).length;

  return (
    <section className="card first-steps" aria-label="First steps">
      <div className="card-head">
        <div className="card-title">First steps <span className="theme-subtle">{count} of {steps.length} done</span></div>
        <button className="btn btn-ghost btn-sm" onClick={hide} title="Hide this list for everyone in this workspace">Hide</button>
      </div>
      <ul>
        {steps.map(s => (
          <li key={s.key} className={done[s.key] ? "done" : ""}>
            <span className="tick" role="img" aria-label={done[s.key] ? "Done" : "To do"}>{done[s.key] ? "✓" : ""}</span>
            <div><strong>{s.title}</strong>{!done[s.key] && <p>{s.text}</p>}</div>
            {!done[s.key] && s.action}
          </li>
        ))}
      </ul>
    </section>
  );
}
