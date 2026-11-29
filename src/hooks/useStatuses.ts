import { useCallback, useEffect, useRef, useState } from "react";

import { getStatuses, PcStatus } from "../backend";

const POLL_INTERVAL_MS = 5000;

/**
 * Polls the status of every saved PC while `enabled` is true (the Quick Access
 * Menu is open), so the plugin causes no network traffic in the background.
 */
export function useStatuses(enabled: boolean) {
  const [statuses, setStatuses] = useState<Record<string, PcStatus>>({});
  const inFlight = useRef(false);

  const refresh = useCallback(async () => {
    // A check can take a couple of seconds; never stack them up.
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      setStatuses(await getStatuses());
    } catch (error) {
      console.error("Deck WoL: status check failed", error);
    } finally {
      inFlight.current = false;
    }
  }, []);

  useEffect(() => {
    if (!enabled) return;
    void refresh();
    const timer = window.setInterval(() => void refresh(), POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [enabled, refresh]);

  return { statuses, refresh };
}
