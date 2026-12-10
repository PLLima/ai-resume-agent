/**
 * Pure, XSS-safe Markdown AST parser tailored for Stage 1 Reasoner blueprints.
 *
 * Supports headings, horizontal rules, nested ordered/unordered lists,
 * blockquotes, fenced code blocks, inline formatting (**bold**, *italic*,
 * `code`, https links), `[TARGET MATCH]` / `[SECONDARY ENTRY]` badges,
 * standard Markdown link-title tooltips (`[Why?](#why "...")`), and automatic
 * lifting of legacy `- **Rationale:** ...` sub-bullets into hover tooltips.
 */

export type InlineToken =
  | { type: 'text'; value: string }
  | { type: 'code'; value: string }
  | { type: 'bold'; children: InlineToken[] }
  | { type: 'italic'; children: InlineToken[] }
  | { type: 'tag'; variant: 'target' | 'secondary'; value: string }
  | { type: 'tooltip'; label: string; rationale: string }
  | { type: 'link'; label: string; href: string; title?: string };

export interface BlueprintListItem {
  marker: string;
  tokens: InlineToken[];
  liftedRationales: string[];
  children: BlueprintListItem[];
}

export type BlueprintBlock =
  | { type: 'heading'; level: 1 | 2 | 3 | 4; tokens: InlineToken[] }
  | { type: 'hr' }
  | { type: 'codeblock'; language: string; code: string }
  | { type: 'blockquote'; tokens: InlineToken[] }
  | { type: 'list'; ordered: boolean; items: BlueprintListItem[] }
  | { type: 'paragraph'; tokens: InlineToken[] };

const RATIONALE_BULLET_RE =
  /^(?:\*{1,2})?(?:rationale|justification|motivo|justificativa|reasoning|why)(?:\*{1,2})?\s*:\s*(?:\*{1,2})?\s*(.+)$/i;

const HEADING_RE = /^(#{1,4})\s+(.+?)\s*#*\s*$/;
const HR_RE = /^(?:[-*_]\s*){3,}$/;
const ORDERED_ITEM_RE = /^(\s*)(\d+)\.\s+(.*)$/;
const UNORDERED_ITEM_RE = /^(\s*)[-*+]\s+(.*)$/;
const FENCE_RE = /^```([a-zA-Z0-9_-]*)\s*$/;

const TOOLTIP_LINK_RE =
  /^\[([^\]]+)\]\((?:#(?:why|rationale|reason|tooltip)|tooltip)\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|\u201c([^\u201d]*)\u201d)\)/i;
const WEB_LINK_RE =
  /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)(?:\s+"((?:[^"\\]|\\.)*)")?\)/i;
const TAG_BOLD_WRAPPED_RE = /^\*\*\[(TARGET MATCH|SECONDARY ENTRY)\]\*\*/;
const TAG_PLAIN_RE = /^\[(TARGET MATCH|SECONDARY ENTRY)\]/;
const INLINE_LATEX_MATH_RE = /^\$([^$\n]{1,40})\$/;
const BOLD_RE = /^\*\*((?:[^*]|\*(?!\*))+)\*\*/;
const ITALIC_RE = /^\*([^*\n]+)\*/;
const CODE_RE = /^`([^`\n]+)`/;

const LATEX_MATH_REPLACEMENTS: ReadonlyArray<readonly [RegExp, string]> = [
  [/\\leftrightarrow\b/g, '↔'],
  [/\\Leftrightarrow\b/g, '⇔'],
  [/\\rightarrow\b|\\to\b/g, '→'],
  [/\\leftarrow\b|\\gets\b/g, '←'],
  [/\\Rightarrow\b/g, '⇒'],
  [/\\Leftarrow\b/g, '⇐'],
  [/\\geq?\b/g, '≥'],
  [/\\leq?\b/g, '≤'],
  [/\\neq?\b/g, '≠'],
  [/\\approx\b/g, '≈'],
  [/\\times\b/g, '×'],
  [/\\pm\b/g, '±'],
  [/\\cdot\b/g, '·'],
  [/\\infty\b/g, '∞'],
  [/\\,/g, '\u2009'],
  [/\\%/g, '%'],
  [/\\&/g, '&'],
];

function convertInlineLatexMath(expr: string): string | null {
  if (!expr.includes('\\')) {
    return null;
  }
  let converted = expr;
  let matched = false;
  for (const [pattern, replacement] of LATEX_MATH_REPLACEMENTS) {
    const next = converted.replace(pattern, replacement);
    if (next !== converted) {
      matched = true;
      converted = next;
    }
  }
  return matched ? converted.trim() : null;
}

function unescapeQuotes(raw: string): string {
  return raw.replace(/\\(["'])/g, '$1').trim();
}

function stripInlineMarkdown(raw: string): string {
  return raw
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .trim();
}

export function parseInlineTokens(input: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  let cursor = 0;

  const pushText = (chunk: string) => {
    if (!chunk) {
      return;
    }
    const prev = tokens[tokens.length - 1];
    if (prev && prev.type === 'text') {
      prev.value += chunk;
    } else {
      tokens.push({ type: 'text', value: chunk });
    }
  };

  while (cursor < input.length) {
    const rest = input.slice(cursor);

    const tooltipMatch = TOOLTIP_LINK_RE.exec(rest);
    if (tooltipMatch) {
      const label = tooltipMatch[1].trim() || 'Why?';
      const rationale = unescapeQuotes(
        tooltipMatch[2] ?? tooltipMatch[3] ?? tooltipMatch[4] ?? '',
      );
      if (rationale) {
        tokens.push({ type: 'tooltip', label, rationale });
      } else {
        pushText(label);
      }
      cursor += tooltipMatch[0].length;
      continue;
    }

    const webLinkMatch = WEB_LINK_RE.exec(rest);
    if (webLinkMatch) {
      tokens.push({
        type: 'link',
        label: webLinkMatch[1].trim(),
        href: webLinkMatch[2],
        title: webLinkMatch[3] ? unescapeQuotes(webLinkMatch[3]) : undefined,
      });
      cursor += webLinkMatch[0].length;
      continue;
    }

    const wrappedTagMatch = TAG_BOLD_WRAPPED_RE.exec(rest);
    if (wrappedTagMatch) {
      tokens.push({
        type: 'tag',
        variant: wrappedTagMatch[1] === 'TARGET MATCH' ? 'target' : 'secondary',
        value: wrappedTagMatch[1],
      });
      cursor += wrappedTagMatch[0].length;
      continue;
    }

    const codeMatch = CODE_RE.exec(rest);
    if (codeMatch) {
      tokens.push({ type: 'code', value: codeMatch[1] });
      cursor += codeMatch[0].length;
      continue;
    }

    const mathMatch = INLINE_LATEX_MATH_RE.exec(rest);
    if (mathMatch) {
      const renderedMath = convertInlineLatexMath(mathMatch[1]);
      if (renderedMath !== null) {
        pushText(renderedMath);
        cursor += mathMatch[0].length;
        continue;
      }
    }

    const boldMatch = BOLD_RE.exec(rest);
    if (boldMatch) {
      tokens.push({
        type: 'bold',
        children: parseInlineTokens(boldMatch[1]),
      });
      cursor += boldMatch[0].length;
      continue;
    }

    const plainTagMatch = TAG_PLAIN_RE.exec(rest);
    if (plainTagMatch) {
      tokens.push({
        type: 'tag',
        variant: plainTagMatch[1] === 'TARGET MATCH' ? 'target' : 'secondary',
        value: plainTagMatch[1],
      });
      cursor += plainTagMatch[0].length;
      continue;
    }

    const italicMatch = ITALIC_RE.exec(rest);
    if (italicMatch) {
      tokens.push({
        type: 'italic',
        children: parseInlineTokens(italicMatch[1]),
      });
      cursor += italicMatch[0].length;
      continue;
    }

    pushText(rest[0]);
    cursor += 1;
  }

  return tokens;
}

interface RawListLine {
  indent: number;
  ordered: boolean;
  marker: string;
  content: string;
}

function matchListLine(line: string): RawListLine | null {
  const ordered = ORDERED_ITEM_RE.exec(line);
  if (ordered) {
    return {
      indent: ordered[1].replace(/\t/g, '  ').length,
      ordered: true,
      marker: `${ordered[2]}.`,
      content: ordered[3].trim(),
    };
  }
  const unordered = UNORDERED_ITEM_RE.exec(line);
  if (unordered) {
    return {
      indent: unordered[1].replace(/\t/g, '  ').length,
      ordered: false,
      marker: '•',
      content: unordered[2].trim(),
    };
  }
  return null;
}

export function parseBlueprintMarkdown(source: string): BlueprintBlock[] {
  const normalized = source.replace(/\r\n/g, '\n');
  const lines = normalized.split('\n');
  const blocks: BlueprintBlock[] = [];
  let idx = 0;

  while (idx < lines.length) {
    const line = lines[idx];
    const trimmed = line.trim();

    if (!trimmed) {
      idx += 1;
      continue;
    }

    const fenceMatch = FENCE_RE.exec(trimmed);
    if (fenceMatch) {
      const language = fenceMatch[1] || '';
      const codeLines: string[] = [];
      idx += 1;
      while (idx < lines.length && !lines[idx].trim().startsWith('```')) {
        codeLines.push(lines[idx]);
        idx += 1;
      }
      if (idx < lines.length) {
        idx += 1;
      }
      blocks.push({
        type: 'codeblock',
        language,
        code: codeLines.join('\n'),
      });
      continue;
    }

    const headingMatch = HEADING_RE.exec(trimmed);
    if (headingMatch) {
      const level = Math.min(4, headingMatch[1].length) as 1 | 2 | 3 | 4;
      blocks.push({
        type: 'heading',
        level,
        tokens: parseInlineTokens(headingMatch[2]),
      });
      idx += 1;
      continue;
    }

    if (HR_RE.test(trimmed)) {
      blocks.push({ type: 'hr' });
      idx += 1;
      continue;
    }

    if (trimmed.startsWith('>')) {
      const quoteLines: string[] = [];
      while (idx < lines.length && lines[idx].trim().startsWith('>')) {
        quoteLines.push(lines[idx].trim().replace(/^>\s?/, ''));
        idx += 1;
      }
      blocks.push({
        type: 'blockquote',
        tokens: parseInlineTokens(quoteLines.join(' ')),
      });
      continue;
    }

    const firstList = matchListLine(line);
    if (firstList) {
      const baseIndent = firstList.indent;
      const rootItems: BlueprintListItem[] = [];
      let currentRoot: BlueprintListItem | null = null;

      while (idx < lines.length) {
        const currentLine = lines[idx];
        const currentTrimmed = currentLine.trim();
        if (!currentTrimmed) {
          // Keep contiguous list blocks together when blank lines sit between items
          const nextNonEmpty = lines
            .slice(idx + 1)
            .find((candidate) => candidate.trim().length > 0);
          if (nextNonEmpty && matchListLine(nextNonEmpty)) {
            idx += 1;
            continue;
          }
          break;
        }

        const parsed = matchListLine(currentLine);
        if (!parsed) {
          // Wrapped continuation line of the last sub-item or root item
          if (currentRoot) {
            const target =
              currentRoot.children[currentRoot.children.length - 1] ??
              currentRoot;
            target.tokens = [
              ...target.tokens,
              { type: 'text', value: ' ' },
              ...parseInlineTokens(currentTrimmed),
            ];
            idx += 1;
            continue;
          }
          break;
        }

        if (parsed.indent <= baseIndent && parsed.ordered === firstList.ordered) {
          currentRoot = {
            marker: parsed.marker,
            tokens: parseInlineTokens(parsed.content),
            liftedRationales: [],
            children: [],
          };
          rootItems.push(currentRoot);
        } else if (currentRoot) {
          const rationaleMatch = RATIONALE_BULLET_RE.exec(parsed.content);
          if (rationaleMatch) {
            const cleanRationale = stripInlineMarkdown(rationaleMatch[1]);
            if (cleanRationale) {
              currentRoot.liftedRationales.push(cleanRationale);
            }
          } else {
            currentRoot.children.push({
              marker: parsed.marker,
              tokens: parseInlineTokens(parsed.content),
              liftedRationales: [],
              children: [],
            });
          }
        } else {
          currentRoot = {
            marker: parsed.marker,
            tokens: parseInlineTokens(parsed.content),
            liftedRationales: [],
            children: [],
          };
          rootItems.push(currentRoot);
        }
        idx += 1;
      }

      blocks.push({
        type: 'list',
        ordered: firstList.ordered,
        items: rootItems,
      });
      continue;
    }

    const paraLines: string[] = [trimmed];
    idx += 1;
    while (idx < lines.length) {
      const nextLine = lines[idx];
      const nextTrimmed = nextLine.trim();
      if (
        !nextTrimmed ||
        HEADING_RE.test(nextTrimmed) ||
        HR_RE.test(nextTrimmed) ||
        FENCE_RE.test(nextTrimmed) ||
        nextTrimmed.startsWith('>') ||
        matchListLine(nextLine) !== null
      ) {
        break;
      }
      paraLines.push(nextTrimmed);
      idx += 1;
    }
    blocks.push({
      type: 'paragraph',
      tokens: parseInlineTokens(paraLines.join('\n')),
    });
  }

  return blocks;
}
