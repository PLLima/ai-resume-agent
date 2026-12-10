import {
  Code,
  Eye,
  HelpCircle,
  Sparkles,
} from 'lucide-react';
import { Fragment, useId, useMemo, useState } from 'react';
import {
  type BlueprintBlock,
  type BlueprintListItem,
  type InlineToken,
  parseBlueprintMarkdown,
} from '../utils/blueprintMarkdown';

interface BlueprintViewerProps {
  value: string;
  onChange: (next: string) => void;
  readOnly?: boolean;
  placeholder?: string;
}

function RationaleTooltip({
  label,
  rationale,
}: {
  label: string;
  rationale: string;
}) {
  const [open, setOpen] = useState(false);
  const tooltipId = useId();
  const displayLabel = label.replace(/\?$/, '') || 'Why';

  return (
    <span
      className="relative mx-1 inline-flex align-baseline"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        aria-describedby={open ? tooltipId : undefined}
        aria-expanded={open}
        aria-label={`Model rationale: ${rationale}`}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex cursor-help select-none items-center gap-1 rounded-full border border-sky-500/35 bg-sky-500/10 px-2 py-0.5 text-[11px] font-semibold text-sky-600 transition-colors hover:bg-sky-500/20 focus:outline-none focus:ring-2 focus:ring-sky-500/40 dark:text-sky-400"
      >
        <HelpCircle className="h-3 w-3 shrink-0" />
        <span>{displayLabel}</span>
      </button>

      {open && (
        <span
          id={tooltipId}
          role="tooltip"
          data-testid="blueprint-rationale-tooltip"
          className="absolute bottom-full left-0 z-30 mb-1.5 w-72 max-w-[min(22rem,75vw)] cursor-text select-text rounded-lg border border-border-subtle bg-surface-panel p-2.5 text-left text-[11px] font-normal leading-relaxed text-text-primary shadow-xl"
        >
          <span className="mb-1 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-sky-600 dark:text-sky-400">
            <Sparkles className="h-3 w-3 shrink-0" />
            Reasoner Rationale
          </span>
          <span className="block">{rationale}</span>
        </span>
      )}
    </span>
  );
}

function renderInlineTokens(tokens: InlineToken[], keyPrefix: string) {
  return tokens.map((token, index) => {
    const key = `${keyPrefix}-${index}`;
    if (token.type === 'text') {
      const parts = token.value.split('\n');
      return (
        <Fragment key={key}>
          {parts.map((part, pIdx) => (
            <Fragment key={`${key}-p-${pIdx}`}>
              {pIdx > 0 && <br />}
              {part}
            </Fragment>
          ))}
        </Fragment>
      );
    }
    if (token.type === 'code') {
      return (
        <code
          key={key}
          className="rounded bg-surface-elevated px-1.5 py-0.5 font-mono text-[11px] text-text-primary ring-1 ring-border-subtle/70"
        >
          {token.value}
        </code>
      );
    }
    if (token.type === 'bold') {
      return (
        <strong key={key} className="font-semibold text-text-primary">
          {renderInlineTokens(token.children, key)}
        </strong>
      );
    }
    if (token.type === 'italic') {
      return (
        <em key={key} className="italic text-text-secondary">
          {renderInlineTokens(token.children, key)}
        </em>
      );
    }
    if (token.type === 'tag') {
      const isTarget = token.variant === 'target';
      return (
        <span
          key={key}
          className={`mx-1 inline-flex select-none items-center rounded-full border px-2 py-0.5 text-[10px] font-bold tracking-wide ${
            isTarget
              ? 'border-emerald-500/35 bg-emerald-500/12 text-emerald-600 dark:text-emerald-400'
              : 'border-border-subtle bg-surface-elevated text-text-secondary'
          }`}
        >
          {token.value}
        </span>
      );
    }
    if (token.type === 'tooltip') {
      return (
        <RationaleTooltip
          key={key}
          label={token.label}
          rationale={token.rationale}
        />
      );
    }
    return (
      <a
        key={key}
        href={token.href}
        target="_blank"
        rel="noreferrer"
        title={token.title}
        className="cursor-pointer font-medium text-accent underline decoration-accent/40 hover:decoration-accent"
      >
        {token.label}
      </a>
    );
  });
}

function renderListItem(item: BlueprintListItem, key: string, depth: number) {
  return (
    <li
      key={key}
      className={
        depth === 0
          ? 'rounded-lg border border-border-subtle/70 bg-surface-elevated/40 px-3 py-2'
          : 'pl-1 text-text-secondary'
      }
    >
      <div className="flex items-start gap-2">
        <span className="mt-0.5 shrink-0 font-mono text-[11px] font-semibold text-accent">
          {item.marker}
        </span>
        <div className="min-w-0 flex-1 leading-relaxed">
          <span>{renderInlineTokens(item.tokens, `${key}-tok`)}</span>
          {item.liftedRationales.map((rationale, rIdx) => (
            <RationaleTooltip
              key={`${key}-rat-${rIdx}`}
              label="Why?"
              rationale={rationale}
            />
          ))}
        </div>
      </div>
      {item.children.length > 0 && (
        <ul className="mt-1.5 ml-4 space-y-1 border-l border-border-subtle/80 pl-3 text-xs">
          {item.children.map((child, cIdx) =>
            renderListItem(child, `${key}-c-${cIdx}`, depth + 1),
          )}
        </ul>
      )}
    </li>
  );
}

function renderBlock(block: BlueprintBlock, index: number) {
  const key = `blk-${index}`;
  if (block.type === 'heading') {
    if (block.level === 1 || block.level === 2) {
      return (
        <h3
          key={key}
          className="border-b border-border-subtle pb-1.5 pt-2 text-sm font-bold tracking-tight text-text-primary first:pt-0"
        >
          {renderInlineTokens(block.tokens, key)}
        </h3>
      );
    }
    if (block.level === 3) {
      return (
        <h4
          key={key}
          className="pt-2 text-xs font-bold uppercase tracking-wide text-accent first:pt-0"
        >
          {renderInlineTokens(block.tokens, key)}
        </h4>
      );
    }
    return (
      <h5 key={key} className="pt-1 text-xs font-semibold text-text-primary">
        {renderInlineTokens(block.tokens, key)}
      </h5>
    );
  }
  if (block.type === 'hr') {
    return <hr key={key} className="my-2 border-border-subtle" />;
  }
  if (block.type === 'codeblock') {
    return (
      <pre
        key={key}
        className="overflow-x-auto rounded-lg border border-border-subtle bg-surface-elevated p-3 font-mono text-[11px] leading-relaxed text-text-primary"
      >
        <code>{block.code}</code>
      </pre>
    );
  }
  if (block.type === 'blockquote') {
    return (
      <blockquote
        key={key}
        className="border-l-2 border-accent/60 bg-surface-elevated/50 px-3 py-1.5 text-xs italic text-text-secondary"
      >
        {renderInlineTokens(block.tokens, key)}
      </blockquote>
    );
  }
  if (block.type === 'list') {
    const ListTag = block.ordered ? 'ol' : 'ul';
    return (
      <ListTag key={key} className="space-y-2 text-xs text-text-primary">
        {block.items.map((item, iIdx) =>
          renderListItem(item, `${key}-li-${iIdx}`, 0),
        )}
      </ListTag>
    );
  }
  return (
    <p key={key} className="text-xs leading-relaxed text-text-secondary">
      {renderInlineTokens(block.tokens, key)}
    </p>
  );
}

export function BlueprintViewer({
  value,
  onChange,
  readOnly = false,
  placeholder = "Run Stage 1 or the full streaming pipeline to generate the Reasoner's tagged blueprint...",
}: BlueprintViewerProps) {
  const [mode, setMode] = useState<'rendered' | 'raw'>('rendered');
  const blocks = useMemo(() => parseBlueprintMarkdown(value), [value]);
  const showRaw = mode === 'raw' && !readOnly;

  return (
    <div className="flex min-h-[220px] flex-1 flex-col overflow-hidden rounded-xl border border-border-subtle bg-surface-panel">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-surface-elevated/40 px-3 py-1.5">
        <span className="text-[11px] font-medium text-text-muted">
          {showRaw
            ? 'Raw Markdown Blueprint (editable)'
            : 'Rendered Markdown Blueprint • Hover ? Why badges to inspect model decisions'}
        </span>

        {!readOnly && (
          <div
            role="group"
            aria-label="Blueprint view mode"
            className="inline-flex items-center gap-0.5 rounded-lg border border-border-subtle bg-surface-panel p-0.5"
          >
            <button
              type="button"
              aria-pressed={!showRaw}
              onClick={() => setMode('rendered')}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors ${
                !showRaw
                  ? 'cursor-default bg-accent text-white shadow-xs'
                  : 'cursor-pointer text-text-secondary hover:text-text-primary'
              }`}
            >
              <Eye className="h-3 w-3" />
              Formatted
            </button>
            <button
              type="button"
              aria-pressed={showRaw}
              onClick={() => setMode('raw')}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors ${
                showRaw
                  ? 'cursor-default bg-accent text-white shadow-xs'
                  : 'cursor-pointer text-text-secondary hover:text-text-primary'
              }`}
            >
              <Code className="h-3 w-3" />
              Edit Raw
            </button>
          </div>
        )}
      </div>

      {showRaw ? (
        <textarea
          aria-label="Reasoner blueprint editor"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="min-h-[200px] flex-1 cursor-text resize-none bg-surface-panel p-3 font-mono text-xs leading-relaxed text-text-primary placeholder:text-text-muted focus:outline-none sm:p-4"
        />
      ) : value.trim() ? (
        <div
          data-testid="blueprint-markdown-preview"
          className="flex-1 cursor-text select-text space-y-2.5 overflow-auto p-3 sm:p-4"
        >
          {blocks.map((block, index) => renderBlock(block, index))}
        </div>
      ) : (
        <div className="flex flex-1 items-center justify-center p-6 text-center text-xs text-text-muted">
          {placeholder}
        </div>
      )}
    </div>
  );
}
