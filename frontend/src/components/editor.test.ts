import { Text } from '@codemirror/state';
import { describe, expect, it } from 'vitest';
import type { CompileResponse } from '../api/types';
import {
  buildDefaultFixFeedback,
  toCodeMirrorDiagnostics,
} from '../utils/latexDiagnostics';

describe('toCodeMirrorDiagnostics', () => {
  it('maps pdflatex line errors cleanly and clamps out-of-range line numbers', () => {
    const doc = Text.of([
      '\\documentclass{article}',
      '\\begin{document}',
      '\\badcommand',
      '\\end{document}',
    ]);

    const mapped = toCodeMirrorDiagnostics(doc, [
      { line: 3, message: 'Undefined control sequence.', severity: 'error' },
      { line: 99, message: 'Trailing error.', severity: 'warning' },
    ]);

    expect(mapped).toHaveLength(2);
    expect(mapped[0]).toMatchObject({
      from: doc.line(3).from,
      to: doc.line(3).to,
      severity: 'error',
      message: 'Undefined control sequence.',
    });
    expect(mapped[1]).toMatchObject({
      from: doc.line(4).from,
      to: doc.line(4).to,
      severity: 'warning',
      message: 'Trailing error.',
    });
  });
});

describe('buildDefaultFixFeedback', () => {
  it('combines parsed pdflatex errors and 1-page overflow instructions', () => {
    const compileResult: CompileResponse = {
      artifact_id: 'art-1',
      success: false,
      pdf_path: 'output/resumes/en/doc.pdf',
      tex_path: 'output/resumes/en/doc.tex',
      sanitized_latex: '\\documentclass{article}',
      log_output: '! Undefined control sequence.',
      diagnostics: [
        { line: 12, message: 'Undefined control sequence.', severity: 'error' },
      ],
      page_count: 2,
      page_overflow: true,
    };

    const feedback = buildDefaultFixFeedback(compileResult);
    expect(feedback).toContain('Line 12: Undefined control sequence.');
    expect(feedback).toContain('compiled to 2 pages on a strict 1-page strategy');
  });
});
