import { useEffect, useState } from 'react';

const DARK_MEDIA_QUERY = '(prefers-color-scheme: dark)';

function readSystemPrefersDark(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true;
  }
  return window.matchMedia(DARK_MEDIA_QUERY).matches;
}

/**
 * Subscribe live to the OS light/dark theme preference (`prefers-color-scheme`),
 * keeping `<html class="dark">` synchronized on launch and whenever the OS theme changes.
 */
export function useSystemTheme(): boolean {
  const [isDark, setIsDark] = useState<boolean>(readSystemPrefersDark);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return;
    }

    const mediaQuery = window.matchMedia(DARK_MEDIA_QUERY);
    const syncTheme = () => {
      const dark = mediaQuery.matches;
      setIsDark(dark);
      document.documentElement.classList.toggle('dark', dark);
    };

    syncTheme();

    const handleChange = (event: MediaQueryListEvent) => {
      setIsDark(event.matches);
      document.documentElement.classList.toggle('dark', event.matches);
    };

    if (typeof mediaQuery.addEventListener === 'function') {
      mediaQuery.addEventListener('change', handleChange);
    } else if (typeof mediaQuery.addListener === 'function') {
      mediaQuery.addListener(handleChange);
    }

    window.addEventListener('focus', syncTheme);
    document.addEventListener('visibilitychange', syncTheme);

    return () => {
      if (typeof mediaQuery.removeEventListener === 'function') {
        mediaQuery.removeEventListener('change', handleChange);
      } else if (typeof mediaQuery.removeListener === 'function') {
        mediaQuery.removeListener(handleChange);
      }
      window.removeEventListener('focus', syncTheme);
      document.removeEventListener('visibilitychange', syncTheme);
    };
  }, []);

  return isDark;
}
