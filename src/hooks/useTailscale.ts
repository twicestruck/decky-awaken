import { getTailscale } from "../backend";
import { usePolled } from "./usePolled";

const POLL_INTERVAL_MS = 5000;
const TIMEOUT_MS = 15_000;

/** Tailscale's state on the Steam Deck, checked while the Quick Access Menu is open. */
export function useTailscale(enabled: boolean) {
  const { value, refresh } = usePolled(
    getTailscale,
    enabled,
    POLL_INTERVAL_MS,
    TIMEOUT_MS,
    "Tailscale check",
  );
  return { info: value, refresh };
}
