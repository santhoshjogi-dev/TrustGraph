/**
 * useDebouncedValue — keeps a value lagging behind rapid input changes.
 *
 * Used by the list pages (Customer 360, Audit Logs) so that typing in the
 * search box does not fire one GET request per keystroke: the API query only
 * updates once typing pauses for `delayMs` (the input itself stays
 * controlled and responsive).
 */

import { useEffect, useState } from "react";

export function useDebouncedValue<T>(value: T, delayMs = 250): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}
