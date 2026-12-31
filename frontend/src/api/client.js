/**
 * HiveRunr API client
 *
 * Single source of truth for all fetch calls.  Reads the active workspace
 * from the hr_workspace cookie (set by POST /api/workspaces/:id/switch) and
 * injects it as the X-Workspace-Id header on every request.
 *
 * Usage:
 *   import { api } from '../api/client'
 *
 *   const flows = await listGraphs()   // GET /api/graphs is paginated
 *   const run   = await api('POST', '/api/graphs/5/run', { key: 'val' })
 *
 * Throws an Error with message = the API's detail string on non-2xx responses.
 * Redirects to /login on 401.
 * Returns null on 204 No Content.
 */

/** The workspace chosen in this browser, or null. */
export function getWorkspaceId() {
  const m = document.cookie.match(/(?:^|;\s*)hr_workspace=([^;]+)/)
  return m ? m[1] : null
}

export async function api(method, path, body) {
  const headers = { 'Content-Type': 'application/json' }
  const wid = getWorkspaceId()
  if (wid) headers['X-Workspace-Id'] = wid

  const r = await fetch(path, {
    method,
    headers,
    credentials: 'same-origin',
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  if (r.status === 401) {
    window.location.href = '/login'
    return
  }
  if (!r.ok) {
    const e = await r.json().catch(() => ({ detail: r.statusText }))
    throw new Error(e.detail || r.statusText)
  }
  if (r.status === 204) return null
  return r.json()
}

/** Every flow in the workspace as a plain array (the API returns at most 100 per page). */
export async function listGraphs() {
  const graphs = []
  for (let page = 1, pages = 1; page <= pages; page++) {
    const r = await api('GET', `/api/graphs?page=${page}&page_size=100`)
    if (!r) break   // 401: api() is redirecting to /login
    graphs.push(...r.graphs)
    pages = r.pagination.pages
  }
  return graphs
}

/** The address that starts a flow from outside; served by app/routers/webhooks.py. */
export function webhookUrl(graph) {
  return `${window.location.origin}/webhook/${graph.webhook_token}`
}
