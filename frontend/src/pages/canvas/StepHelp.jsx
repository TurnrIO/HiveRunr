import { useState } from "react";
import { NODE_DEFS } from "./nodeDefs.js";
import HELP from "./stepHelp.json";

const CLOSED = "hr_step_help_closed";

/** Text with `code` and **bold** in it. */
function Rich({ children }) {
  return children.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((part, i) =>
    part.startsWith("`") ? <code key={i}>{part.slice(1, -1)}</code>
    : part.startsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong>
    : part);
}

/** What a step does, which credential it needs and what it passes on. The texts are in stepHelp.json. */
export function StepHelp({ node }) {
  const [open, setOpen] = useState(() => !localStorage.getItem(CLOSED));
  const { type, config = {} } = node.data;
  const help = HELP[type];
  if (!help) return null;

  const fields = NODE_DEFS[type].fields;
  // The setting that chooses between the operations, and what is chosen now
  const chooser = help.operations && fields.find(f => f.options && f.options[0] in help.operations);
  const chosen  = chooser && (config[chooser.k] || chooser.options[0]);
  const operation = help.operations?.[chosen];
  const output  = operation ? operation.output : help.output;
  const { credential } = help;

  function toggle(e) {
    e.preventDefault();   // the browser would report the change only later
    setOpen(!open);
    if (open) localStorage.setItem(CLOSED, "1"); else localStorage.removeItem(CLOSED);
  }

  return (
    <details className={`step-help${help.warn ? " warn" : ""}`} open={open}>
      <summary onClick={toggle}>About this step</summary>
      <p><Rich>{help.text}</Rich></p>
      {operation && <p><code>{chosen}</code>: <Rich>{operation.text}</Rich></p>}
      {help.tip && <p><Rich>{help.tip}</Rich></p>}
      {credential && (
        <p>
          {credential.when ? `${credential.when}, make` : "Make"} a <strong>{credential.label}</strong> credential on
          the <a href="/credentials" target="_blank" rel="noreferrer">Credentials</a> page
          {credential.value && <>, with {credential.value} as its value,</>}
          {credential.json && <>, with this as its value: <code>{JSON.stringify(credential.json)}</code></>}
          {credential.json ? ". Enter its name below." : " and enter its name below."}
        </p>
      )}
      {output && (
        <p>
          Passes on {output.map((name, i) => <span key={name}>{i > 0 && ", "}<code>{name}</code></span>)}.
          {" "}In a later step, write <code>{`{{${node.id}.${output[0]}}}`}</code>.
        </p>
      )}
    </details>
  );
}
