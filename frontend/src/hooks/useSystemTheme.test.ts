import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useSystemTheme } from './useSystemTheme';

describe('useSystemTheme', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.documentElement.classList.remove('dark');
  });

  it('matches OS theme on mount and updates live when prefers-color-scheme changes', () => {
    let matches = false;
    const listeners = new Set<(event: MediaQueryListEvent) => void>();

    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({
        get matches() {
          return matches;
        },
        media: '(prefers-color-scheme: dark)',
        addEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => {
          listeners.add(cb);
        },
        removeEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => {
          listeners.delete(cb);
        },
      })),
    );

    const { result } = renderHook(() => useSystemTheme());
    expect(result.current).toBe(false);
    expect(document.documentElement.classList.contains('dark')).toBe(false);

    act(() => {
      matches = true;
      for (const listener of listeners) {
        listener({ matches: true } as MediaQueryListEvent);
      }
    });

    expect(result.current).toBe(true);
    expect(document.documentElement.classList.contains('dark')).toBe(true);

    vi.unstubAllGlobals();
  });
});
