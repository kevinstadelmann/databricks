import { useEffect, useState } from 'react';

// Charts render on a canvas, which can't resolve CSS variables. Read the semantic tokens
// (--success, --destructive, ...) from the stylesheet so chart series use the same
// meaning-carrying colors as the rest of the UI, including in dark mode.
export function useTokenColors<const T extends readonly string[]>(tokens: T): string[] {
  const read = () => {
    if (typeof window === 'undefined') return tokens.map(() => '');
    const style = getComputedStyle(document.documentElement);
    return tokens.map((t) => style.getPropertyValue(t).trim());
  };
  const [colors, setColors] = useState<string[]>(read);

  useEffect(() => {
    const update = () => setColors(read());
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
    return () => observer.disconnect();
    // tokens is a constant tuple at call sites
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return colors;
}
