import { useCallback, useEffect, useRef, useState } from "react";

import { withTimeout } from "../backend";

// One lost answer can happen. After this many failed checks in a row, the
// last value is cleared rather than shown as if it were current.
const FAILURES_BEFORE_CLEARING = 2;

/**
 * Loads a value now and every `intervalMs` while `enabled` (the Quick Access
 * Menu is open), so nothing runs in the background.
 *
 * - Checks never overlap. A refresh asked for during a check runs right after
 *   it instead of being dropped, so results always reflect the latest action.
 *   The promise `refresh()` returns settles once that newer check is done.
 * - Each check gives up after `timeoutMs`, so one lost answer can't stop polling.
 *   `failing` turns true after repeated failures, and the old value is cleared.
 * - When disabled, nothing is checked, the last value is cleared and late
 *   answers are ignored, so reopening the menu never shows old information.
 */
export function usePolled<T>(
  load: () => Promise<T>,
  enabled: boolean,
  intervalMs: number,
  timeoutMs: number,
  label: string,
) {
  const [value, setValue] = useState<T | null>(null);
  const [failing, setFailing] = useState(false);
  const running = useRef<Promise<void> | null>(null);
  const again = useRef(false);
  const failures = useRef(0);
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;

  const checkUntilSettled = useCallback(async () => {
    do {
      again.current = false;
      try {
        const result = await withTimeout(load(), timeoutMs, `${label} timed out`);
        failures.current = 0;
        if (enabledRef.current) {
          setValue(result);
          setFailing(false);
        }
      } catch (error) {
        console.error(`Awaken: ${label} failed`, error);
        failures.current += 1;
        if (failures.current >= FAILURES_BEFORE_CLEARING && enabledRef.current) {
          setValue(null);
          setFailing(true);
        }
      }
    } while (again.current && enabledRef.current);
  }, [load, timeoutMs, label]);

  const refresh = useCallback((): Promise<void> => {
    if (!enabledRef.current) return Promise.resolve();
    if (running.current) {
      again.current = true;
      return running.current;
    }
    const run = checkUntilSettled().finally(() => {
      running.current = null;
    });
    running.current = run;
    return run;
  }, [checkUntilSettled]);

  useEffect(() => {
    if (!enabled) {
      setValue(null);
      setFailing(false);
      failures.current = 0;
      return;
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), intervalMs);
    return () => window.clearInterval(timer);
  }, [enabled, intervalMs, refresh]);

  return { value, failing, refresh };
}
