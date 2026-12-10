import { describe, expect, it } from 'vitest';
import { extractSafePdfLinks, isSafePdfLinkUrl } from './pdfLinks';

describe('pdfLinks', () => {
  it('allows https, http, mailto, and tel URLs while rejecting unsafe schemes', () => {
    expect(isSafePdfLinkUrl('https://github.com/PLLima')).toBe(true);
    expect(isSafePdfLinkUrl('http://127.0.0.1:8000/api/artifacts/1/pdf')).toBe(true);
    expect(isSafePdfLinkUrl('mailto:contact@pllima.com')).toBe(true);
    expect(isSafePdfLinkUrl('tel:+330672434611')).toBe(true);

    expect(isSafePdfLinkUrl('javascript:alert(1)')).toBe(false);
    expect(isSafePdfLinkUrl('file:///etc/passwd')).toBe(false);
    expect(isSafePdfLinkUrl('data:text/html,hi')).toBe(false);
    expect(isSafePdfLinkUrl('https://example.com\nfoo')).toBe(false);
    expect(isSafePdfLinkUrl('')).toBe(false);
  });

  it('projects PDF Link annotations into CSS viewport rectangles and filters unsafe targets', () => {
    const viewport = {
      width: 600,
      height: 800,
      convertToViewportRectangle: ([x1, y1, x2, y2]: number[]) => [
        x1,
        800 - y2,
        x2,
        800 - y1,
      ],
    };

    const links = extractSafePdfLinks(
      [
        {
          subtype: 'Link',
          url: 'mailto:contact@pllima.com',
          rect: [200, 740, 340, 756],
        },
        {
          subtype: 'Link',
          unsafeUrl: 'https://www.linkedin.com/in/pedro-lubaszewski',
          rect: [80, 720, 260, 734],
        },
        {
          subtype: 'Link',
          url: 'javascript:evil()',
          rect: [10, 10, 100, 30],
        },
        {
          subtype: 'Widget',
          url: 'https://ignored.example.com',
          rect: [10, 10, 100, 30],
        },
      ],
      viewport,
    );

    expect(links).toEqual([
      {
        href: 'mailto:contact@pllima.com',
        left: 200,
        top: 44,
        width: 140,
        height: 16,
      },
      {
        href: 'https://www.linkedin.com/in/pedro-lubaszewski',
        left: 80,
        top: 66,
        width: 180,
        height: 14,
      },
    ]);
  });
});
