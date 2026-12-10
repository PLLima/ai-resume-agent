import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import {
  StreamLanguage,
  defaultHighlightStyle,
  syntaxHighlighting,
} from '@codemirror/language';
import { stex } from '@codemirror/legacy-modes/mode/stex';
import { lintGutter, setDiagnostics } from '@codemirror/lint';
import { Compartment, EditorState } from '@codemirror/state';
import { oneDark } from '@codemirror/theme-one-dark';
import {
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
  placeholder,
} from '@codemirror/view';
import { useEffect, useRef } from 'react';
import type { LatexDiagnostic } from '../api/types';
import { toCodeMirrorDiagnostics } from '../utils/latexDiagnostics';

export interface EditorFocusRequest {
  line: number;
  seq: number;
}

interface LatexEditorProps {
  value: string;
  onChange: (nextValue: string) => void;
  diagnostics: LatexDiagnostic[];
  isDark: boolean;
  readOnly?: boolean;
  focusRequest?: EditorFocusRequest | null;
  onCompileShortcut?: () => void;
}

const baseEditorTheme = EditorView.theme({
  '&': {
    height: '100%',
    fontSize: '12.5px',
    fontFamily: 'var(--font-mono)',
  },
  '.cm-scroller': {
    overflow: 'auto',
    lineHeight: '1.6',
  },
  '.cm-content': {
    cursor: 'text',
  },
  '.cm-gutters': {
    borderRight: '1px solid var(--border-subtle)',
    cursor: 'default',
    userSelect: 'none',
  },
  '.cm-lint-marker': {
    cursor: 'help',
  },
});

const lightEditorTheme = EditorView.theme(
  {
    '&': {
      backgroundColor: '#ffffff',
      color: '#111827',
    },
    '.cm-gutters': {
      backgroundColor: '#f5f7fa',
      color: '#6b7280',
    },
    '.cm-activeLine': {
      backgroundColor: '#eef2f688',
    },
    '.cm-activeLineGutter': {
      backgroundColor: '#e2e8f0',
    },
  },
  { dark: false },
);

export function LatexEditor({
  value,
  onChange,
  diagnostics,
  isDark,
  readOnly = false,
  focusRequest = null,
  onCompileShortcut,
}: LatexEditorProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const themeCompartmentRef = useRef(new Compartment());
  const readOnlyCompartmentRef = useRef(new Compartment());
  const onChangeRef = useRef(onChange);
  const onCompileRef = useRef(onCompileShortcut);

  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  useEffect(() => {
    onCompileRef.current = onCompileShortcut;
  }, [onCompileShortcut]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const themeCompartment = themeCompartmentRef.current;
    const readOnlyCompartment = readOnlyCompartmentRef.current;

    const state = EditorState.create({
      doc: value,
      extensions: [
        lineNumbers(),
        highlightActiveLineGutter(),
        highlightActiveLine(),
        history(),
        lintGutter(),
        StreamLanguage.define(stex),
        syntaxHighlighting(defaultHighlightStyle, { fallback: true }),
        EditorView.lineWrapping,
        placeholder('Generated LaTeX code will appear here (Ctrl+Enter to recompile)...'),
        baseEditorTheme,
        themeCompartment.of(isDark ? oneDark : lightEditorTheme),
        readOnlyCompartment.of(EditorState.readOnly.of(readOnly)),
        keymap.of([
          {
            key: 'Mod-Enter',
            run: () => {
              onCompileRef.current?.();
              return true;
            },
          },
          ...defaultKeymap,
          ...historyKeymap,
        ]),
        EditorView.updateListener.of((update) => {
          if (update.docChanged) {
            onChangeRef.current(update.state.doc.toString());
          }
        }),
      ],
    });

    const view = new EditorView({ state, parent: container });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
    // Mount CodeMirror once; dynamic updates are synced via transactions/compartments below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }
    const currentText = view.state.doc.toString();
    if (value !== currentText) {
      view.dispatch({
        changes: { from: 0, to: currentText.length, insert: value },
      });
    }
  }, [value]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }
    view.dispatch({
      effects: themeCompartmentRef.current.reconfigure(
        isDark ? oneDark : lightEditorTheme,
      ),
    });
  }, [isDark]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }
    view.dispatch({
      effects: readOnlyCompartmentRef.current.reconfigure(
        EditorState.readOnly.of(readOnly),
      ),
    });
  }, [readOnly]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }
    const cmDiagnostics = toCodeMirrorDiagnostics(view.state.doc, diagnostics);
    view.dispatch(setDiagnostics(view.state, cmDiagnostics));
  }, [diagnostics, value]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view || !focusRequest) {
      return;
    }
    const clampedLine = Math.min(Math.max(focusRequest.line, 1), view.state.doc.lines);
    const lineInfo = view.state.doc.line(clampedLine);
    view.dispatch({
      selection: { anchor: lineInfo.from },
      effects: EditorView.scrollIntoView(lineInfo.from, { y: 'center' }),
    });
    view.focus();
  }, [focusRequest]);

  return (
    <div
      ref={containerRef}
      data-testid="latex-codemirror"
      aria-label="LaTeX CodeMirror editor"
      className={`h-full w-full overflow-hidden rounded-b-xl bg-surface-panel ${
        readOnly ? '[&_.cm-content]:cursor-default' : ''
      }`}
    />
  );
}
