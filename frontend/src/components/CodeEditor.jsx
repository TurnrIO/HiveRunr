import { useEffect, useRef } from "react";
import { basicSetup } from "codemirror";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView, keymap } from "@codemirror/view";
import { indentWithTab } from "@codemirror/commands";
import { indentUnit } from "@codemirror/language";
import { python } from "@codemirror/lang-python";
import { oneDark } from "@codemirror/theme-one-dark";

const layout = EditorView.theme({
  "&": { height: "100%", fontSize: "13px" },
  ".cm-scroller": { overflow: "auto" },
});

/**
 * Python editor. Load it with React.lazy: it is large and only one page needs it.
 *
 * `value` is only the starting text. To show other text, mount a new editor with
 * another `key`. Later edits are reported through `onChange(text)`.
 */
export default function CodeEditor({ value, onChange, dark = false, readOnly = false }) {
  const hostRef     = useRef(null);
  const viewRef     = useRef(null);
  const themeRef    = useRef(new Compartment());
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    const view = new EditorView({
      parent: hostRef.current,
      doc: value,
      extensions: [
        basicSetup,
        keymap.of([indentWithTab]),
        indentUnit.of("    "),
        python(),
        layout,
        themeRef.current.of(dark ? oneDark : []),
        EditorState.readOnly.of(readOnly),
        EditorView.contentAttributes.of({ "aria-label": "Script editor" }),
        EditorView.updateListener.of(u => { if (u.docChanged) onChangeRef.current?.(u.state.doc.toString()); }),
      ],
    });
    viewRef.current = view;
    return () => view.destroy();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Switch the theme in place, so unsaved text and the cursor stay
  useEffect(() => {
    viewRef.current.dispatch({ effects: themeRef.current.reconfigure(dark ? oneDark : []) });
  }, [dark]);

  return <div ref={hostRef} style={{ height: "100%" }} />;
}
