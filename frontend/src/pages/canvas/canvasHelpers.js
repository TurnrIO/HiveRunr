/**
 * canvasHelpers.js
 * Pure utility functions shared across canvas components.
 * No React imports — safe to import anywhere.
 */

// ── Auto-layout (BFS column assignment) ───────────────────────────────────────
export function computeAutoLayout(nodes, edges) {
  const ids  = nodes.map(n => n.id);
  const indeg = Object.fromEntries(ids.map(id => [id, 0]));
  const succ  = Object.fromEntries(ids.map(id => [id, []]));

  edges.forEach(e => {
    if (succ[e.source] !== undefined && indeg[e.target] !== undefined) {
      succ[e.source].push(e.target);
      indeg[e.target]++;
    }
  });

  const depth   = Object.fromEntries(ids.map(id => [id, 0]));
  const visited = new Set();
  const queue   = ids.filter(id => indeg[id] === 0);

  while (queue.length) {
    const n = queue.shift();
    if (visited.has(n)) continue;
    visited.add(n);
    (succ[n] || []).forEach(nb => {
      depth[nb] = Math.max(depth[nb], depth[n] + 1);
      indeg[nb]--;
      if (indeg[nb] === 0) queue.push(nb);
    });
  }

  const cols = {};
  ids.forEach(id => {
    const d = depth[id] || 0;
    if (!cols[d]) cols[d] = [];
    cols[d].push(id);
  });

  const COL_W = 265, ROW_H = 130, PAD_X = 60, PAD_Y = 80;
  const newPos = {};
  Object.entries(cols).forEach(([col, nodeIds]) => {
    const c = parseInt(col);
    nodeIds.forEach((id, row) => {
      newPos[id] = { x: PAD_X + c * COL_W, y: PAD_Y + row * ROW_H };
    });
  });

  return nodes.map(n => ({ ...n, position: newPos[n.id] || n.position }));
}

/** The flow as the server stores it, without what only the canvas needs. */
export function serialiseGraph(nodes, edges) {
  return {
    nodes: nodes.map(n => ({
      id: n.id, type: n.data.type, position: n.position,
      data: {
        label:       n.data.label    || "",
        config:      n.data.config   || {},
        disabled:    !!n.data.disabled,
        retry_max:   n.data.retry_max   || 0,
        retry_delay: n.data.retry_delay || 5,
        fail_mode:   n.data.fail_mode   || "abort",
      },
    })),
    edges: edges.map(e => ({
      id: e.id, source: e.source, target: e.target,
      sourceHandle: e.sourceHandle || null,
      targetHandle: e.targetHandle || null,
      label: e.label,
    })),
  };
}

// ── Sub-flow extraction ──────────────────────────────────────────────────────
/** Whether a text in the step's settings has a placeholder for the step with this ID. */
const refersTo = id => new RegExp(`(\\{\\{\\s*)${id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?=\\s*[.[|}])`, "g");

function replaceRefs(node, id, newRef) {
  const config = Object.fromEntries(Object.entries(node.data.config || {}).map(([k, v]) =>
    [k, typeof v === "string" ? v.replace(refersTo(id), (_, open) => open + newRef) : v]));
  return { ...node, data: { ...node.data, config } };
}

/**
 * Split the selected steps off into a flow of their own, called by a step with callId.
 * Returns { subNodes, subEdges, nodes, edges }, or { error } when the result would work differently.
 */
export function extractSubflow(allNodes, allEdges, callId) {
  const selected = allNodes.filter(n => n.selected);
  const steps    = selected.filter(n => n.data.type !== "note");
  const inside   = new Set(selected.map(n => n.id));
  const name     = id => { const n = allNodes.find(x => x.id === id); return `"${n?.data.label || id}"`; };
  const inner    = allEdges.filter(e => inside.has(e.source) && inside.has(e.target));
  const incoming = allEdges.filter(e => !inside.has(e.source) && inside.has(e.target));
  const outgoing = allEdges.filter(e => inside.has(e.source) && !inside.has(e.target));
  const rest     = allNodes.filter(n => !inside.has(n.id));

  if (!steps.length) return { error: "Select at least one step" };
  const before = [...new Set(incoming.map(e => e.source))];
  if (before.length > 1)
    return { error: `Only one step may come before the selection, but ${before.map(name).join(" and ")} do` };
  if (new Set(incoming.map(e => e.sourceHandle || "")).size > 1)
    return { error: `The selection follows more than one branch of ${name(before[0])}` };
  const branching = outgoing.find(e => ["action.condition", "action.switch", "action.loop"].includes(allNodes.find(n => n.id === e.source)?.data.type));
  if (branching)
    return { error: `Also select the steps after ${name(branching.source)}, or leave that step out` };
  const last = steps.filter(n => !inner.some(e => e.source === n.id));
  if (outgoing.length && (last.length !== 1 || outgoing.some(e => e.source !== last[0].id)))
    return { error: "The steps after the selection must all follow its last step" };
  for (const n of steps)
    for (const other of rest)
      if (other.id !== before[0] && refersTo(other.id).test(JSON.stringify(n.data.config || {})))
        return { error: `${name(n.id)} uses the output of ${name(other.id)}: select that step too` };

  const minX = Math.min(...selected.map(n => n.position.x));
  const minY = Math.min(...selected.map(n => n.position.y));
  const left = before.length ? 300 : 60;
  let subNodes = selected.map(n => ({ ...n, position: { x: n.position.x - minX + left, y: n.position.y - minY + 60 } }));
  let subEdges = inner;
  if (before.length) {
    // The new flow starts with what the step before the selection gave it
    const startId = "start";
    const start = { id: startId, position: { x: 60, y: 60 },
                    data: { type: "trigger.manual", label: "Start", config: {}, retry_max: 0, retry_delay: 5 } };
    subNodes = [start, ...subNodes.map(n => replaceRefs(n, before[0], startId))];
    subEdges = [...incoming.map(e => ({ id: e.id, source: startId, target: e.target })), ...inner];
  }

  let nodes = rest;
  for (const n of steps) nodes = nodes.map(r => replaceRefs(r, n.id, `${callId}.${n.id}`));
  return {
    subNodes, subEdges, nodes,
    edges: [
      ...allEdges.filter(e => !inside.has(e.source) && !inside.has(e.target)),
      ...incoming.slice(0, 1).map(e => ({ ...e, target: callId, targetHandle: null })),
      ...outgoing.map(e => ({ ...e, source: callId, sourceHandle: null })),
    ],
  };
}

// ── Switch paths ───────────────────────────────────────────────────────────────
/**
 * The paths of a Switch step: [{ id, name }], one for each case and one for no match.
 * null while the cases are not valid JSON. path_of() in action_switch.py makes the same ids.
 */
export function switchPaths(config) {
  let cases;
  try { cases = JSON.parse(config?.cases || "[]"); } catch { return null; }
  if (!Array.isArray(cases) || cases.some(c => !c || typeof c !== "object")) return null;
  const names = cases.map(c => c.label || ("match" in c ? c.match : "")).map(n => typeof n === "string" ? n : JSON.stringify(n));
  return [...[...new Set(names)].map(name => ({ id: `case:${name}`, name })), { id: "else", name: "no match" }];
}

/** The edges after the settings of a Switch changed: a case that got another name keeps its connections. */
export function renameSwitchPaths(edges, nodeId, before, after) {
  const [old, now] = [switchPaths(before), switchPaths(after)];
  if (!old || !now || old.length !== now.length) return edges;
  const gone = old.filter(p => !now.some(q => q.id === p.id));
  const made = now.filter(p => !old.some(q => q.id === p.id));
  if (gone.length !== 1 || made.length !== 1) return edges;
  return edges.map(e => e.source === nodeId && e.sourceHandle === gone[0].id ? { ...e, sourceHandle: made[0].id } : e);
}

// ── Flow validation ────────────────────────────────────────────────────────────
export const REQUIRED_FIELDS = {
  "trigger.cron":         ["cron"],
  "trigger.email":        ["credential"],
  "trigger.rss":          ["url"],
  "action.http_request":  ["url"],
  "action.claude":        ["prompt"],
  "action.gemini":        ["prompt"],
  "action.ollama":        ["model", "prompt"],
  "action.classify":      ["categories"],
  "action.extract":       ["fields"],
  "action.send_email":    ["to", "subject"],
  "action.icloud_mail":   ["credential"],
  "action.icloud_send":   ["credential", "to", "subject"],
  "action.icloud_calendar": ["credential"],
  "action.ssh":           ["host", "command"],
  "action.sftp":          ["host", "remote_path"],
  "action.call_graph":    ["graph_id"],
  "action.slack":         ["message"],
  "action.discord":       ["message"],
  "action.telegram":      ["chat_id", "text"],
  "action.llm_call":      ["prompt"],
  "action.run_script":    ["script"],
  "action.transform":     ["expression"],
  "action.condition":     ["expression"],
  "action.switch":        ["value", "cases"],
  "action.github":        ["repo", "action"],
  "action.google_sheets": ["spreadsheet_id", "action"],
  "action.notion":        ["action"],
  "action.postgres":      ["query"],
  "action.mysql":         ["query"],
  "action.mongodb":       ["database", "collection", "operation"],
  "action.s3":            ["bucket", "operation"],
  "action.airtable":      ["operation"],
  "action.hubspot":       ["operation"],
  "action.jira":          ["operation"],
  "action.twilio":        ["operation"],
  "action.graphql":       ["query"],
  "action.redis":         ["operation"],
  "action.pdf":           ["html"],
  "action.wait_for_approval": ["to"],
};

/**
 * Compute validation issues for a SINGLE node.
 * Returns an array of { level: "error"|"warning", msg: string }.
 * Pass credNames as a Set<string> for credential checking.
 */
export function nodeIssues(node, edges, credNames) {
  if (!node.data || node.data.type === "note" || node.data.disabled) return [];
  const issues    = [];
  const label     = node.data.label || node.data.type || node.id;
  const isTrigger = node.data.type?.startsWith("trigger.");
  const cfg       = node.data.config || {};
  const creds     = credNames instanceof Set ? credNames : new Set(credNames || []);

  // Disconnected non-trigger node
  const connectedIds = new Set([...edges.map(e => e.source), ...edges.map(e => e.target)]);
  if (!isTrigger && !connectedIds.has(node.id))
    issues.push({ level: "warning", msg: "Not connected to any other node" });

  // Required fields
  (REQUIRED_FIELDS[node.data.type] || []).forEach(f => {
    if (!cfg[f] || !String(cfg[f]).trim())
      issues.push({ level: "warning", msg: `Required field "${f}" is empty` });
  });

  // Paths of a Switch
  if (node.data.type === "action.switch") {
    const paths = switchPaths(cfg);
    const used  = edges.filter(e => e.source === node.id).map(e => e.sourceHandle);
    if (!paths) issues.push({ level: "warning", msg: "The cases are not valid JSON" });
    else new Set(used).forEach(h => {
      if (h && !paths.some(p => p.id === h))
        issues.push({ level: "warning", msg: `A path leaves from the case "${h.replace("case:", "")}", which is not there` });
    });
    if (used.some(h => !h))
      issues.push({ level: "warning", msg: "A connection is not tied to a case, so it is followed every time" });
  }

  // Credential field by name (when a "credential" field is used)
  const credField = cfg.credential;
  if (credField && credField.trim() && !creds.has(credField.trim()))
    issues.push({ level: "warning", msg: `credential "${credField}" does not exist`, setup: true, credential: true });

  // Inline {{creds.name}} references
  const configStr = JSON.stringify(cfg);
  [...configStr.matchAll(/\{\{creds\.([^.}]+)/g)].forEach(m => {
    const name = m[1].trim();
    if (!creds.has(name))
      issues.push({ level: "warning", msg: `credential "${name}" does not exist`, setup: true, credential: true });
  });

  // Placeholders left over from a template, such as YOUR_URL
  new Set(configStr.match(/\bYOUR_[A-Z_]+/g)).forEach(p =>
    issues.push({ level: "warning", msg: `replace ${p}`, setup: true }));

  return issues;
}

export function validateFlow(nodes, edges, credentials) {
  const issues   = [];
  const triggers = nodes.filter(n => n.data.type?.startsWith("trigger.") && !n.data.disabled);
  const credNames = new Set((credentials || []).map(c => c.name));

  if (triggers.length === 0)
    issues.push({ level: "error", msg: "No trigger node — the flow can't start" });

  nodes.forEach(node => {
    if (node.data.type === "note" || node.data.disabled) return;
    const label = node.data.label || node.data.type || node.id;
    nodeIssues(node, edges, credNames).forEach(iss =>
      issues.push({ ...iss, msg: `"${label}" — ${iss.msg}` })
    );
  });

  return issues;
}

// ── Variable autocomplete helpers ──────────────────────────────────────────────
export function flattenVarPaths(obj, nodeId, nodeLabel, prefix, depth) {
  prefix = prefix || "";
  depth  = depth  || 0;
  const results = [];
  if (!obj || typeof obj !== "object" || depth > 3) return results;

  if (Array.isArray(obj)) {
    obj.slice(0, 2).forEach((item, i) => {
      const p = prefix ? `${prefix}[${i}]` : `[${i}]`;
      results.push({ template: `{{${nodeId}.${p}}}`, label: p, nodeLabel });
      results.push(...flattenVarPaths(item, nodeId, nodeLabel, p, depth + 1));
    });
    return results;
  }

  for (const k of Object.keys(obj)) {
    if (k.startsWith("__")) continue;
    const p = prefix ? `${prefix}.${k}` : k;
    results.push({ template: `{{${nodeId}.${p}}}`, label: p, nodeLabel });
    if (obj[k] && typeof obj[k] === "object" && !Array.isArray(obj[k]))
      results.push(...flattenVarPaths(obj[k], nodeId, nodeLabel, p, depth + 1));
  }
  return results;
}

export function buildVarList(targetNodeId, allNodes, edges, credentials) {
  const vars = [];

  const upstreamIds = edges.filter(e => e.target === targetNodeId).map(e => e.source);
  for (const upId of upstreamIds) {
    const upNode   = allNodes.find(n => n.id === upId);
    if (!upNode) continue;
    const nodeLabel = upNode.data.label || upNode.data.type || upId;
    const output    = upNode.data._runOutput;
    if (output && !output.__truncated && typeof output === "object") {
      const paths = flattenVarPaths(output, upId, nodeLabel, "", 0);
      vars.push(...paths);
      if (!paths.length)
        vars.push({ template: `{{${upId}}}`, label: "(output)", nodeLabel });
    } else {
      vars.push({ template: `{{${upId}}}`, label: "(run flow to see fields)", nodeLabel, dimmed: true });
    }
  }

  if (credentials && credentials.length) {
    for (const c of credentials)
      vars.push({ template: `{{creds.${c.name}}}`, label: `creds.${c.name}`, nodeLabel: "Credentials", isCred: true });
  }
  return vars;
}
