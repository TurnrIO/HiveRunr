import { useCallback, useEffect, useState } from "react";
import { PageHeader } from "../../components/PageHeader.jsx";
import { api } from "../../api/client.js";
import { useAuth } from "../../contexts/AuthContext.jsx";
import { useWorkspace } from "../../contexts/WorkspaceContext.jsx";
import { ConfirmModal } from "../../components/ConfirmModal.jsx";

const PLANS = {
  enterprise: ["No limits", ""],
  pro:        ["Pro", "50 flows, 20 members, 5,000 runs a day"],
  free:       ["Free", "5 flows, 3 members, 100 runs a day"],
};
const planName = plan => PLANS[plan]?.[0] || plan;

function PlanSelect({ value, onChange, ...props }) {
  return (
    <select value={value} onChange={e => onChange(e.target.value)} style={{ fontSize: 13, padding: "6px 8px" }} {...props}>
      {Object.entries(PLANS).map(([plan, [name, about]]) => (
        <option key={plan} value={plan}>{about ? `${name}: ${about}` : name}</option>
      ))}
    </select>
  );
}

/** What the workspace has, with a bar for what its plan limits. */
function Usage({ usage }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 16, marginTop: 14 }}>
      {[["flows", "Flows"], ["members", "Members"], ["runs", "Runs in 24 hours"]].map(([key, label]) => {
        const { used, limit } = usage[key];
        const full = limit !== null && used >= limit;
        return (
          <div key={key}>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{label}</div>
            <div style={{ fontSize: 15, fontWeight: 600, margin: "2px 0 6px" }}>
              {used.toLocaleString()}{limit !== null && ` of ${limit.toLocaleString()}`}
              {full && <span style={{ fontSize: 12, color: "var(--danger)", marginLeft: 8 }}>Limit reached</span>}
            </div>
            {limit !== null && (
              <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={limit} aria-valuenow={Math.min(used, limit)}
                style={{ height: 6, borderRadius: 3, background: "var(--border)", overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${Math.min(100, used / limit * 100)}%`,
                  background: full ? "var(--danger)" : "var(--accent)" }} />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

const WS_ROLE_COLORS = { owner: "var(--warn)", admin: "var(--accent-2)", viewer: "var(--text-muted-2)" };

export function Workspaces({ showToast }) {
  const { currentUser: user } = useAuth();
  const { activeWorkspace, refreshWorkspaces, switchWorkspace } = useWorkspace();
  const isOwner = user?.role === "owner";
  const isAdmin = isOwner || user?.role === "admin";

  const [ws,           setWs]           = useState(null);
  const [allWs,        setAllWs]        = useState([]);
  const [members,      setMembers]      = useState([]);
  const [allUsers,     setAllUsers]     = useState([]);
  const [loading,      setLoading]      = useState(true);
  const [renaming,     setRenaming]     = useState(false);
  const [editingName,  setEditingName]  = useState(false);
  const [newName,      setNewName]      = useState("");
  const [addUserId,    setAddUserId]    = useState("");
  const [addRole,      setAddRole]      = useState("viewer");
  const [addBusy,      setAddBusy]      = useState(false);
  const [showCreate,   setShowCreate]   = useState(false);
  const [createName,   setCreateName]   = useState("");
  const [createPlan,   setCreatePlan]   = useState("enterprise");
  const [usage,        setUsage]        = useState(null);
  const [createBusy,   setCreateBusy]   = useState(false);
  const [confirmState, setConfirmState] = useState(null);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    try {
      const _isOwner = user?.role === "owner";
      const [myList, usersResp] = await Promise.all([
        api("GET", "/api/workspaces/my/list"),
        api("GET", "/api/users"),
      ]);
      const list = myList || [];
      setAllUsers(usersResp || []);
      setAllWs(_isOwner ? list : []);
      const wsId = activeWorkspace?.id;
      const active = (wsId ? list.find(w => String(w.id) === String(wsId)) : null) || list[0];
      if (active) {
        setWs(active);
        setNewName(active.name);
        setEditingName(false);
        const [mem, use] = await Promise.all([
          api("GET", `/api/workspaces/${active.id}/members`),
          api("GET", `/api/workspaces/${active.id}/usage`),
        ]);
        setMembers(mem || []);
        setUsage(use);
      } else {
        setWs(null);
        setMembers([]);
      }
    } catch (e) {
      setWs(null);
      setAllWs([]);
      setMembers([]);
      setAllUsers([]);
      if (!silent) showToast(e.message, "error");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [activeWorkspace?.id, showToast, user?.role]);

  useEffect(() => { if (user?.id) load(); }, [load, user?.id]);

  const rename = async (e) => {
    e.preventDefault();
    if (!ws || !newName.trim() || newName.trim() === ws.name) return;
    setRenaming(true);
    try {
      const updated = await api("PATCH", `/api/workspaces/${ws.id}`, { name: newName.trim() });
      setWs(updated);
      setNewName(updated.name);
      setEditingName(false);
      setAllWs(prev => prev.map(w => w.id === updated.id ? { ...w, name: updated.name } : w));
      await refreshWorkspaces();
      showToast("Workspace renamed");
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setRenaming(false);
    }
  };

  const changePlan = async (plan) => {
    try {
      await api("PATCH", `/api/workspaces/${ws.id}`, { plan });
      await load({ silent: true });
      showToast("Plan changed");
    } catch (e) { showToast(e.message, "error"); }
  };

  const addMember = async (e) => {
    e.preventDefault();
    if (!ws || !addUserId) return;
    setAddBusy(true);
    try {
      await api("PUT", `/api/workspaces/${ws.id}/members`, { user_id: parseInt(addUserId), role: addRole });
      await load({ silent: true });
      setAddUserId(""); setAddRole("viewer");
      showToast("Member added");
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setAddBusy(false);
    }
  };

  const changeRole = async (userId, role) => {
    if (!ws) return;
    try {
      await api("PUT", `/api/workspaces/${ws.id}/members`, { user_id: userId, role });
      await load({ silent: true });
      showToast("Role updated");
    } catch (e) { showToast(e.message, "error"); }
  };

  const removeMember = (userId, username) => {
    setConfirmState({
      message: `Remove ${username} from this workspace?`,
      confirmLabel: "Remove",
      fn: async () => {
        try {
          await api("DELETE", `/api/workspaces/${ws.id}/members/${userId}`);
          await load({ silent: true });
          showToast("Member removed");
        } catch (e) { showToast(e.message, "error"); }
      }
    });
  };

  const createWorkspace = async (e) => {
    e.preventDefault();
    if (!createName.trim()) return;
    setCreateBusy(true);
    try {
      await api("POST", "/api/workspaces", { name: createName.trim(), plan: createPlan });
      setCreateName(""); setCreatePlan("enterprise"); setShowCreate(false);
      await load();
      await refreshWorkspaces();
      showToast("Workspace created — switch to it using the sidebar or the table below");
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setCreateBusy(false);
    }
  };

  const deleteWorkspace = (w) => {
    setConfirmState({
      message: `Delete workspace "${w.name}"? This cannot be undone.`,
      confirmLabel: "Delete",
      fn: async () => {
        try {
          await api("DELETE", `/api/workspaces/${w.id}`);
          await load({ silent: true });
          await refreshWorkspaces();
          showToast("Workspace deleted");
        } catch (e) {
          showToast(e.message, "error");
        }
      }
    });
  };

  const switchTo = async (w) => {
    try {
      const workspace = await switchWorkspace(w.id);
      showToast(`Switched to ${workspace.name}`);
    } catch (e) { showToast(e.message, "error"); }
  };

  const nonMemberUsers = allUsers.filter(u => !members.find(m => m.user_id === u.id));

  if (loading) return <div className="page"><div className="empty-state">Loading…</div></div>;

  return (
    <div className="page">
      <PageHeader title="Workspaces" desc="Each workspace has its own flows, runs, schedules, credentials and members." />

      {!ws && (
        <div className="card theme-panel-warn">
          <div style={{ color: "var(--warn)", fontSize: 13 }}>
            ⚠ No active workspace found. Switch to one using the table below, or create a new one.
          </div>
        </div>
      )}

      {/* ── Current workspace ── */}
      {ws && (
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <div>
              <div className="card-title" style={{ marginBottom: 2 }}>Current: {ws.name}</div>
              <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>
                Slug: <code className="theme-inline-code">{ws.slug}</code>
                {!isOwner && <>&nbsp;·&nbsp; Plan: <span style={{ color: "var(--text-muted)" }}>{planName(ws.plan)}</span></>}
              </div>
            </div>
            {isAdmin && !editingName && (
              <button className="btn btn-ghost" style={{ fontSize: 12 }}
                onClick={() => { setNewName(ws.name); setEditingName(true); }}>✏ Rename</button>
            )}
          </div>
          {editingName && (
            <form onSubmit={rename} style={{ display: "flex", gap: 10, alignItems: "flex-end" }}>
              <div className="form-group" style={{ flex: 1, marginBottom: 0 }}>
                <label>New Name</label>
                <input value={newName} onChange={e => setNewName(e.target.value)} required autoFocus />
              </div>
              <button type="submit" className="btn btn-primary"
                disabled={renaming || !newName.trim() || newName.trim() === ws.name}>
                {renaming ? "Saving…" : "Save"}
              </button>
              <button type="button" className="btn btn-ghost" onClick={() => setEditingName(false)}>Cancel</button>
            </form>
          )}
          {isOwner && (
            <div className="form-group" style={{ marginBottom: 0, maxWidth: 340 }}>
              <label htmlFor="ws-plan">Plan</label>
              <PlanSelect id="ws-plan" value={ws.plan} onChange={changePlan} />
              <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 4 }}>
                A lower plan removes nothing: it only stops new flows, members and runs above its limits.
              </div>
            </div>
          )}
          {usage && <Usage usage={usage} />}
        </div>
      )}

      {/* ── Members ── */}
      {ws && (
        <div className="card">
          <div className="card-title">Members</div>
          <table>
            <thead><tr><th>User</th><th>Workspace Role</th>{isAdmin && <th></th>}</tr></thead>
            <tbody>
              {members.map(m => {
                const isMe      = user?.id === m.user_id;
                const isWsOwner = m.role === "owner";
                return (
                  <tr key={m.user_id}>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <div style={{
                          width: 26, height: 26, borderRadius: "50%", flexShrink: 0,
                          background: (WS_ROLE_COLORS[m.role] || "var(--text-muted-2)") + "22",
                          border: `1px solid ${(WS_ROLE_COLORS[m.role] || "#64748b")}55`,
                          display: "flex", alignItems: "center", justifyContent: "center",
                          fontSize: 11, fontWeight: 700, color: WS_ROLE_COLORS[m.role] || "var(--text-muted-2)",
                        }}>
                          {(m.username || "?")[0].toUpperCase()}
                        </div>
                        <span style={{ fontWeight: 500 }}>{m.username}
                          {isMe && <span style={{ fontSize: 10, color: "var(--text-muted-2)", marginLeft: 5 }}>(you)</span>}
                        </span>
                      </div>
                    </td>
                    <td>
                      {isAdmin && !isWsOwner ? (
                        <select value={m.role} onChange={e => changeRole(m.user_id, e.target.value)}
                          style={{ fontSize: 12, padding: "3px 6px" }}>
                          <option value="viewer">viewer</option>
                          <option value="admin">admin</option>
                          <option value="owner">owner</option>
                        </select>
                      ) : (
                        <span style={{ fontSize: 12, color: WS_ROLE_COLORS[m.role] || "var(--text-muted-2)", fontWeight: 600, textTransform: "capitalize" }}>{m.role}</span>
                      )}
                    </td>
                    {isAdmin && (
                      <td style={{ textAlign: "right" }}>
                        {!isWsOwner && !isMe && (
                          <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 8px", color: "var(--danger)" }}
                            onClick={() => removeMember(m.user_id, m.username)}>Remove</button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
              {members.length === 0 && <tr><td colSpan={3} className="theme-subtle">No members have been added.</td></tr>}
            </tbody>
          </table>
          {isAdmin && nonMemberUsers.length > 0 && (
            <form onSubmit={addMember} style={{ display: "flex", gap: 10, alignItems: "flex-end", marginTop: 16, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
              <div className="form-group" style={{ flex: 1, marginBottom: 0 }}>
                <label>Add Member</label>
                <select value={addUserId} onChange={e => setAddUserId(e.target.value)} required
                  style={{ width: "100%", fontSize: 13, padding: "6px 8px" }}>
                  <option value="">— select user —</option>
                  {nonMemberUsers.map(u => (
                    <option key={u.id} value={u.id}>{u.username} ({u.email})</option>
                  ))}
                </select>
              </div>
              <div className="form-group" style={{ width: 130, marginBottom: 0 }}>
                <label>Role</label>
                <select value={addRole} onChange={e => setAddRole(e.target.value)}
                  style={{ width: "100%", fontSize: 13, padding: "6px 8px" }}>
                  <option value="viewer">viewer</option>
                  <option value="admin">admin</option>
                  <option value="owner">owner</option>
                </select>
              </div>
              <button type="submit" className="btn btn-primary" disabled={addBusy || !addUserId}>
                {addBusy ? "Adding…" : "+ Add"}
              </button>
            </form>
          )}
        </div>
      )}

      {/* ── All workspaces (owner only) ── */}
      {isOwner && (
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>All Workspaces</div>
            <button className="btn btn-primary" style={{ fontSize: 12 }}
              onClick={() => setShowCreate(s => !s)}>
              {showCreate ? "Cancel" : "+ New Workspace"}
            </button>
          </div>
          {showCreate && (
            <form onSubmit={createWorkspace} style={{ display: "flex", gap: 10, alignItems: "flex-end", marginBottom: 16, paddingBottom: 14, borderBottom: "1px solid var(--border)" }}>
              <div className="form-group" style={{ flex: 1, marginBottom: 0 }}>
                <label>Workspace Name</label>
                <input value={createName} onChange={e => setCreateName(e.target.value)}
                  required placeholder="e.g. Acme Corp" autoFocus />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label htmlFor="new-ws-plan">Plan</label>
                <PlanSelect id="new-ws-plan" value={createPlan} onChange={setCreatePlan} />
              </div>
              <button type="submit" className="btn btn-primary" disabled={createBusy}>
                {createBusy ? "Creating…" : "Create"}
              </button>
            </form>
          )}
          {allWs.length === 0
            ? <div className="empty-state">No workspaces found.</div>
            : (
            <table>
              <thead><tr><th>Name</th><th>Slug</th><th>Plan</th><th>Members</th><th></th></tr></thead>
              <tbody>
                {allWs.map(w => {
                  const isCurrent = ws && w.id === ws.id;
                  return (
                    <tr key={w.id} style={isCurrent ? { background: "var(--bg-soft)" } : {}}>
                      <td>
                        <span style={{ fontWeight: 600 }}>{w.name}</span>
                        {isCurrent && <span className="theme-chip theme-chip-accent" style={{ fontSize: 10, marginLeft: 6 }}>current</span>}
                      </td>
                      <td><code style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{w.slug}</code></td>
                      <td style={{ fontSize: 12, color: "var(--text-muted)" }}>{planName(w.plan)}</td>
                      <td style={{ fontSize: 12, color: "var(--text-muted)" }}>{w.member_count ?? "—"}</td>
                      <td style={{ textAlign: "right" }}>
                        {!isCurrent && (
                          <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 8px", marginRight: 4 }}
                            onClick={() => switchTo(w)}>Switch</button>
                        )}
                        {w.slug !== "default" && (
                          <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 8px", color: "var(--danger)" }}
                            onClick={() => deleteWorkspace(w)}>Delete</button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      )}

      {confirmState && (
        <ConfirmModal
          message={confirmState.message}
          confirmLabel={confirmState.confirmLabel}
          onConfirm={() => { confirmState.fn(); setConfirmState(null); }}
          onCancel={() => setConfirmState(null)}
        />
      )}
    </div>
  );
}
