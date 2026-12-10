import { describe, expect, it } from 'vitest';
import {
  parseBlueprintMarkdown,
  parseInlineTokens,
} from './blueprintMarkdown';

describe('blueprintMarkdown parser', () => {
  it('parses [Why?](#why "...") tooltips, [TARGET MATCH] tags, bold, and inline code', () => {
    const tokens = parseInlineTokens(
      '**Master of Engineering** (`cs-1`) — **[TARGET MATCH]** [Why?](#why "Direct alignment with systems architecture track.")',
    );
    expect(tokens).toContainEqual({
      type: 'tag',
      variant: 'target',
      value: 'TARGET MATCH',
    });
    expect(tokens).toContainEqual({
      type: 'tooltip',
      label: 'Why?',
      rationale: 'Direct alignment with systems architecture track.',
    });
    expect(tokens).toContainEqual({ type: 'code', value: 'cs-1' });
  });

  it('lifts legacy Rationale sub-bullets into hover tooltips on the parent entry', () => {
    const markdown = [
      '### 1. Education',
      '',
      '1. **Master of Engineering** — **[TARGET MATCH]**',
      '   - **Location:** `France`',
      '   - **Rationale:** Ongoing Grande École degree directly aligned with the role.',
    ].join('\n');

    const blocks = parseBlueprintMarkdown(markdown);
    expect(blocks).toHaveLength(2);
    expect(blocks[0].type).toBe('heading');
    expect(blocks[1].type).toBe('list');
    if (blocks[1].type === 'list') {
      expect(blocks[1].items).toHaveLength(1);
      expect(blocks[1].items[0].liftedRationales).toEqual([
        'Ongoing Grande École degree directly aligned with the role.',
      ]);
      // Only Location remains as a visible sub-bullet; Rationale moved to tooltip
      expect(blocks[1].items[0].children).toHaveLength(1);
    }
  });

  it('ignores unsafe javascript: links and preserves safe https links', () => {
    const unsafe = parseInlineTokens('[Click](javascript:alert(1))');
    expect(unsafe.every((t) => t.type !== 'link')).toBe(true);

    const safe = parseInlineTokens(
      '[Stripe](https://stripe.com "Payments infrastructure")',
    );
    expect(safe).toEqual([
      {
        type: 'link',
        label: 'Stripe',
        href: 'https://stripe.com',
        title: 'Payments infrastructure',
      },
    ]);
  });

  it('does not leak trailing ** when [TARGET MATCH] shares a bold span with the entry title', () => {
    const tokens = parseInlineTokens(
      '**[TARGET MATCH] Master of Engineering — CentraleSupélec** (`France`)',
    );
    expect(tokens).toEqual([
      {
        type: 'bold',
        children: [
          { type: 'tag', variant: 'target', value: 'TARGET MATCH' },
          { type: 'text', value: ' Master of Engineering — CentraleSupélec' },
        ],
      },
      { type: 'text', value: ' (' },
      { type: 'code', value: 'France' },
      { type: 'text', value: ')' },
    ]);
  });

  it('renders inline LaTeX math symbols cleanly while preserving dollar amounts and curly-quote tooltips', () => {
    const tokens = parseInlineTokens(
      'Bullets (`highlights` $\\rightarrow$ `detailedDescription`) and cost $10 to $20 [Why?](#why \u201cDirect evidence of academic honors.\u201d)',
    );
    expect(tokens).toContainEqual({ type: 'text', value: ' → ' });
    expect(tokens).toContainEqual({ type: 'text', value: ') and cost $10 to $20 ' });
    expect(tokens).toContainEqual({
      type: 'tooltip',
      label: 'Why?',
      rationale: 'Direct evidence of academic honors.',
    });
  });
});
