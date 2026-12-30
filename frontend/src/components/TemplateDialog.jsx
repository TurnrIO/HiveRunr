import "./templates.css";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client.js";
import { useFocusTrap } from "./useFocusTrap.js";

const ADD_LATER = "";

function CredentialSelect({ item, credentials, value, onChange }) {
  const fits = credentials.filter(c => item.types.includes(c.type));
  const others = credentials.filter(c => !item.types.includes(c.type));
  const option = c => <option key={c.name} value={c.name}>{c.name}</option>;
  return (
    <select className="field-input" id={`setup-${item.key}`} value={value} onChange={e => onChange(e.target.value)}>
      <option value={ADD_LATER}>Choose later</option>
      {fits.map(option)}
      {others.length > 0 && <optgroup label="Other credentials">{others.map(option)}</optgroup>}
    </select>
  );
}

/**
 * Asks for what a template needs, then creates the flow.
 *
 * Props: template (from GET /api/templates), onClose, onCreated(flow), showToast
 */
export function TemplateDialog({ template, onClose, onCreated, showToast }) {
  const [name, setName] = useState(template.name);
  const [answers, setAnswers] = useState({});
  const [credentials, setCredentials] = useState([]);
  const [busy, setBusy] = useState(false);
  const ref = useRef(null);
  useFocusTrap(ref, onClose);

  const needsCredential = template.setup.some(s => s.kind === "credential");
  const answer = (key, value) => setAnswers(a => ({ ...a, [key]: value }));

  const loadCredentials = useCallback(async () => {
    if (!needsCredential) return;
    try {
      const list = await api("GET", "/api/credentials") || [];
      setCredentials(list);
      // Pick the credential for the user when only one fits
      setAnswers(a => {
        const next = { ...a };
        for (const s of template.setup) {
          const fits = list.filter(c => s.types?.includes(c.type));
          if (next[s.key] === undefined && fits.length === 1) next[s.key] = fits[0].name;
        }
        return next;
      });
    } catch (e) { showToast(e.message, "error"); }
  }, [needsCredential, template, showToast]);

  useEffect(() => {
    loadCredentials();
    window.addEventListener("focus", loadCredentials);   // back from adding one in another tab
    return () => window.removeEventListener("focus", loadCredentials);
  }, [loadCredentials]);

  const missing = template.setup.filter(s => !(answers[s.key] || "").trim());

  async function create(e) {
    e.preventDefault();
    setBusy(true);
    try {
      onCreated(await api("POST", `/api/templates/${template.slug}/use`, { name, answers }));
    } catch (err) {
      showToast(err.message, "error");
      setBusy(false);
    }
  }

  return (
    <div className="modal-overlay" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <form className="modal template-dialog" ref={ref} role="dialog" aria-modal="true" aria-label={template.name} onSubmit={create}>
        <h2>{template.name}</h2>
        <p className="hint">{template.description}</p>

        <label htmlFor="setup-name">Name of your flow</label>
        <input className="field-input" id="setup-name" value={name} onChange={e => setName(e.target.value)} required />

        {template.setup.map(s => (
          <div key={s.key}>
            <label htmlFor={`setup-${s.key}`}>{s.label}</label>
            {s.kind === "credential"
              ? <CredentialSelect item={s} credentials={credentials} value={answers[s.key] || ADD_LATER} onChange={v => answer(s.key, v)} />
              : <input className="field-input" id={`setup-${s.key}`} placeholder={s.placeholder} value={answers[s.key] || ""} onChange={e => answer(s.key, e.target.value)} />}
            {s.hint && <div className="hint small">{s.hint}</div>}
          </div>
        ))}
        {needsCredential && (
          <div className="hint small">
            Not in the list? <a href="/credentials" target="_blank" rel="noopener">Add a credential ↗</a> and come back here.
          </div>
        )}

        <p className="hint" role="status">
          {missing.length === 0
            ? "✓ Ready to run as soon as it is created."
            : "You can fill in the rest later. Until then the flow stays switched off."}
        </p>
        <div className="modal-btns">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy || !name.trim()}>{busy ? "Creating…" : "Create flow"}</button>
        </div>
      </form>
    </div>
  );
}
