import { useState, useEffect, useRef, useCallback, Fragment } from "react";
import { Outlet, NavLink, useNavigate } from "react-router-dom";
import { useWorkspace } from "../contexts/WorkspaceContext.jsx";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useTheme } from "../contexts/ThemeContext.jsx";
import { useFocusTrap } from "../components/useFocusTrap.js";
import { Toast } from "../components/Toast.jsx";
import { Icon } from "../components/Icon.jsx";
import { CommandPalette } from "../components/CommandPalette.jsx";

// staff: hidden from viewers, who may not open it
// ── Navigation pages ─────────────────────────────────────────────────────
export const PAGES = [
  { path: "/",            icon: "dashboard",   label: "Dashboard" },
  { path: "/graphs",      icon: "flows",       label: "Flows",       group: "Build" },
  { path: "/templates",   icon: "templates",   label: "Templates" },
  { path: "/scripts",     icon: "scripts",     label: "Scripts", staff: true },
  { path: "/credentials", icon: "credentials", label: "Credentials" },
  { path: "/schedules",   icon: "schedules",   label: "Schedules" },
  { path: "/logs",        icon: "runs",        label: "Runs",        group: "Monitor" },
  { path: "/metrics",     icon: "metrics",     label: "Metrics" },
  { path: "/audit",       icon: "audit",       label: "Audit Log", staff: true },
  { path: "/users",       icon: "users",       label: "Users",       group: "Manage", staff: true },
  { path: "/workspaces",  icon: "workspaces",  label: "Workspaces", staff: true },
  { path: "/settings",    icon: "settings",    label: "Settings", staff: true },
  { path: "/system",      icon: "system",      label: "System", staff: true },
];

// ── Keyboard shortcuts modal ──────────────────────────────────────────────
const ADMIN_SHORTCUTS = [
  { key: "Ctrl+K", desc: "Open global search / command palette" },
  { key: "?",      desc: "Toggle this cheatsheet" },
  { key: "Escape", desc: "Close sidebar / cheatsheet / palette" },
];

function AdminShortcutsModal({ onClose }) {
  const ref = useRef(null);
  useFocusTrap(ref, onClose);
  return (
    <div className="modal-overlay" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" style={{ maxWidth: 380, padding: "18px 20px" }} ref={ref}
        role="dialog" aria-modal="true" aria-label="Keyboard shortcuts"
        onClick={e => e.stopPropagation()}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
          <span style={{ fontWeight: 700, fontSize: 14, color: "var(--text)" }}>Keyboard shortcuts</span>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "10px 18px", alignItems: "center" }}>
          {ADMIN_SHORTCUTS.map(({ key, desc }) => (
            <Fragment key={key}>
              <kbd className="theme-kbd-inline">{key}</kbd>
              <span style={{ color: "var(--text-muted)", fontSize: 13 }}>{desc}</span>
            </Fragment>
          ))}
        </div>
        <div style={{ marginTop: 16, paddingTop: 12, borderTop: "1px solid var(--border)",
          fontSize: 11, color: "var(--text-muted-3)", textAlign: "center" }}>
          Press <kbd className="theme-kbd-inline small">?</kbd> anywhere to show this
        </div>
      </div>
    </div>
  );
}

// ── AdminLayout — sidebar + main content area ─────────────────────────────
export function AdminLayout({ showToast }) {
  const { currentUser, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { workspaces, activeWorkspace, switchWorkspace } = useWorkspace();
  const [sidebarOpen, setSidebarOpen]     = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [showPalette, setShowPalette]     = useState(false);
  const [versionInfo, setVersionInfo]     = useState(null);
  const [updateDismissed, setUpdateDismissed] = useState(() => {
    try { return localStorage.getItem("hr_update_dismissed") || ""; } catch { return ""; }
  });
  const navigate = useNavigate();

  // Fetch version info once
  useEffect(() => {
    fetch("/api/version", { credentials: "same-origin" })
      .then(r => r.ok ? r.json() : null)
      .then(v => { if (v) setVersionInfo(v); })
      .catch(() => {});
  }, []);

  // Global keyboard shortcuts
  useEffect(() => {
    function onKey(e) {
      const tag = document.activeElement?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || document.activeElement?.isContentEditable) return;
      if (e.key === "?") { setShowShortcuts(s => !s); }
      if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); setShowPalette(s => !s); }
      if (e.key === "Escape") { setShowShortcuts(false); setSidebarOpen(false); setShowPalette(false); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const themeLabel = theme === "dark" ? "Switch to light theme" : "Switch to dark theme";
  const showUpdateBanner = versionInfo?.update_available && versionInfo.latest !== updateDismissed;

  return (
    <>
      {/* ── Update banner ───────────────────────────────────────────────── */}
      {showUpdateBanner && (
        <div className="update-banner" role="alert">
          <span>🆕</span>
          <span style={{ flex: 1 }}>
            HiveRunr <strong>v{versionInfo.latest}</strong> is available — you're on v{versionInfo.current}.{" "}
            <a href={versionInfo.release_url || "https://github.com/TurnrIO/HiveRunr/releases"}
              target="_blank" rel="noopener">
              View release notes ↗
            </a>
          </span>
          <button onClick={() => {
            const v = versionInfo.latest;
            try { localStorage.setItem("hr_update_dismissed", v); } catch {}
            setUpdateDismissed(v);
          }} aria-label="Dismiss update notification">✕</button>
        </div>
      )}

      {/* ── Hamburger (mobile) ──────────────────────────────────────────── */}
      <button className="hamburger" aria-label="Open navigation menu" aria-expanded={sidebarOpen}
        onClick={() => setSidebarOpen(o => !o)}>☰</button>

      {/* ── Sidebar overlay ─────────────────────────────────────────────── */}
      <div className={`sidebar-overlay${sidebarOpen ? " sidebar-open" : ""}`}
        onClick={() => setSidebarOpen(false)} aria-hidden="true" />

      {/* ── Sidebar ─────────────────────────────────────────────────────── */}
      <div className={`sidebar${sidebarOpen ? " sidebar-open" : ""}`}
        role="navigation" aria-label="Main navigation">
        <div className="logo"><Icon name="logo" size={18} />HiveRunr</div>
        <button className="sidebar-search" onClick={() => setShowPalette(true)}>
          <Icon name="search" size={14} />Search<kbd className="theme-kbd">Ctrl+K</kbd>
        </button>

        {/* Workspace selector */}
        {workspaces.length > 1 && (
          <div className="sidebar-section">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
              <div className="sidebar-section-label">Workspace</div>
              {(currentUser?.role === "owner" || currentUser?.role === "admin") && (
                <button className="sidebar-ghost-btn" onClick={() => navigate("/workspaces")}
                  title="Workspace settings" aria-label="Workspace settings"><Icon name="settings" size={13} /></button>
              )}
            </div>
            <select value={activeWorkspace?.id || ""} onChange={async e => {
              const nextId = parseInt(e.target.value, 10);
              if (!nextId || nextId === activeWorkspace?.id) return;
              try {
                const workspace = await switchWorkspace(nextId);
                setSidebarOpen(false);
                showToast?.(`Switched to ${workspace.name}`);
              } catch (err) {
                showToast?.(err.message || "Workspace switch failed", "error");
              }
            }}
              className="workspace-select">
              {workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          </div>
        )}

        {workspaces.length === 1 && activeWorkspace && (
          <div className="sidebar-section">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 2 }}>
              <div className="sidebar-section-label">Workspace</div>
              {(currentUser?.role === "owner" || currentUser?.role === "admin") && (
                <button className="sidebar-ghost-btn" onClick={() => navigate("/workspaces")}
                  title="Workspace settings" aria-label="Workspace settings"><Icon name="settings" size={13} /></button>
              )}
            </div>
            <div className="workspace-title">{activeWorkspace.name}</div>
          </div>
        )}

        {/* Nav links — scrollable so footer stays pinned */}
        <div className="sidebar-nav">
          {PAGES.filter(p => !(p.staff && currentUser?.role === "viewer")).map(p => (
            <Fragment key={p.path}>
              {p.group && <div className="nav-group">{p.group}</div>}
              <NavLink to={p.path} end={p.path === "/"}
                className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}
                onClick={() => setSidebarOpen(false)}>
                <Icon name={p.icon} />{p.label}
              </NavLink>
            </Fragment>
          ))}
        </div>

        <div className="sidebar-footer">
          <div className="sidebar-links">
            <a href="/docs" target="_blank" rel="noopener">API docs</a>
            {currentUser?.role !== "viewer" && (
              <a href="/flower/" target="_blank" rel="noopener" title="Flower: tasks and workers">Workers</a>
            )}
            {versionInfo && (
              showUpdateBanner
                ? <a href={versionInfo.release_url || "https://github.com/TurnrIO/HiveRunr/releases"}
                    target="_blank" rel="noopener" className="version-chip update-avail"
                    title={`v${versionInfo.latest} available`}>↑ v{versionInfo.latest}</a>
                : <span className="version-chip" title={`HiveRunr v${versionInfo.current}`}>v{versionInfo.current}</span>
            )}
          </div>
          {currentUser && (
            <div className="sidebar-user">
              <div className="profile-avatar">{currentUser.username[0].toUpperCase()}</div>
              <div style={{ overflow: "hidden", flex: 1 }}>
                <div className="profile-name">{currentUser.username}</div>
                <div className="profile-role">{currentUser.role}</div>
              </div>
              <button className="icon-btn" onClick={() => setShowShortcuts(true)}
                title="Keyboard shortcuts" aria-label="Keyboard shortcuts"><Icon name="keyboard" /></button>
              <button className="icon-btn" onClick={toggleTheme} title={themeLabel} aria-label={themeLabel}>
                <Icon name={theme === "dark" ? "sun" : "moon"} />
              </button>
              <button className="icon-btn" onClick={logout} title="Sign out" aria-label="Sign out"><Icon name="signout" /></button>
            </div>
          )}
        </div>
      </div>

      {/* ── Main content ────────────────────────────────────────────────── */}
      <div className="main">
        <Outlet context={{ showToast }} />
      </div>

      {showShortcuts && <AdminShortcutsModal onClose={() => setShowShortcuts(false)} />}
      <CommandPalette open={showPalette} viewer={currentUser?.role === "viewer"} onClose={() => setShowPalette(false)} navigate={navigate} />
    </>
  );
}
