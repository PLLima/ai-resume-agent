import type { Diagnostic } from '@codemirror/lint';
import type { Text } from '@codemirror/state';
import type { CompileResponse, LatexDiagnostic } from '../api/types';

/**
 * Map parsed pdflatex line diagnostics into CodeMirror lint annotations clamped
 * safely within the current document's line range.
 */
export function toCodeMirrorDiagnostics(
  doc: Text,
  diagnostics: LatexDiagnostic[],
): Diagnostic[] {
  if (doc.length === 0 || diagnostics.length === 0) {
    return [];
  }
  const results: Diagnostic[] = [];
  for (const item of diagnostics) {
    const clampedLineNum = Math.min(Math.max(item.line ?? 1, 1), doc.lines);
    const lineInfo = doc.line(clampedLineNum);
    results.push({
      from: lineInfo.from,
      to:
        lineInfo.to > lineInfo.from
          ? lineInfo.to
          : Math.min(lineInfo.from + 1, doc.length),
      severity: item.severity === 'warning' ? 'warning' : 'error',
      message: item.message,
      source: 'pdflatex',
    });
  }
  return results;
}

/**
 * Construct default repair instructions from compiler errors and/or 1-page overflow.
 */
export function buildDefaultFixFeedback(
  compileResult: CompileResponse | null,
): string {
  if (!compileResult) {
    return '';
  }
  const parts: string[] = [];

  if (compileResult.diagnostics.length > 0) {
    const formatted = compileResult.diagnostics
      .map((diag) =>
        diag.line !== null ? `Line ${diag.line}: ${diag.message}` : diag.message,
      )
      .join('\n');
    parts.push(`Fix these pdflatex errors:\n${formatted}`);
  }

  if (compileResult.page_overflow && compileResult.page_count !== null) {
    parts.push(
      `Document compiled to ${compileResult.page_count} pages on a strict 1-page strategy. ` +
        'Tighten vertical spacing or trim bullet phrasing so it fits cleanly on 1 page without losing key facts.',
    );
  }

  return parts.join('\n\n');
}
