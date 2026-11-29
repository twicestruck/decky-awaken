import { getStatuses, PcStatus } from "../backend";
import { usePolled } from "./usePolled";

// Checks by name are cheap and accurate, so status can follow the PC closely.
const POLL_INTERVAL_MS = 2000;
const TIMEOUT_MS = 15_000;
const NONE: Record<string, PcStatus> = {};

/** The status of every saved PC, checked while the Quick Access Menu is open. */
export function useStatuses(enabled: boolean) {
  const { value, failing, refresh } = usePolled(
    getStatuses,
    enabled,
    POLL_INTERVAL_MS,
    TIMEOUT_MS,
    "status check",
  );
  return { statuses: value ?? NONE, failing, refresh };
}
