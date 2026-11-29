import { toaster } from "@decky/api";
import { PanelSection, PanelSectionRow, ToggleField } from "@decky/ui";
import { useEffect, useRef, useState } from "react";

import { errorMessage, setTailscale, TailscaleInfo, withTimeout } from "../backend";

// Turning on can take a while: connecting, then waiting for it to be ready.
const SWITCH_TIMEOUT_MS = 60_000;

interface TailscaleToggleProps {
  info: TailscaleInfo;
  /** Called after switching, so Tailscale's state and the PCs' status are checked again. */
  onChanged: () => void;
}

/**
 * Connects or disconnects Tailscale on the Steam Deck. Labelled so it's clear
 * this is the Deck's Tailscale, not the PC.
 */
export function TailscaleToggle({ info, onChanged }: TailscaleToggleProps) {
  // While switching, show the requested state; afterwards, the confirmed one
  // until the next regular check agrees, so the toggle never flips back.
  const [pending, setPending] = useState<boolean | null>(null);
  const [confirmed, setConfirmed] = useState<boolean | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    if (confirmed !== null && info.connected === confirmed) setConfirmed(null);
  }, [info.connected, confirmed]);

  const toggle = async (on: boolean) => {
    if (busy.current) return;
    busy.current = true;
    setPending(on);
    try {
      const result = await withTimeout(
        setTailscale(on),
        SWITCH_TIMEOUT_MS,
        "Tailscale didn't answer in time.",
      );
      if (result.ok) {
        setConfirmed(result.connected);
      } else {
        toaster.toast({
          title: on ? "Couldn't turn Tailscale on" : "Couldn't turn Tailscale off",
          body: result.error,
        });
      }
    } catch (error) {
      toaster.toast({ title: "Couldn't change Tailscale", body: errorMessage(error) });
    } finally {
      busy.current = false;
      setPending(null);
      onChanged();
    }
  };

  return (
    <PanelSection title="Tailscale">
      <PanelSectionRow>
        <ToggleField
          label="Tailscale on this Steam Deck"
          description={describe(info, pending, confirmed)}
          checked={pending ?? confirmed ?? info.connected}
          onChange={toggle}
        />
      </PanelSectionRow>
    </PanelSection>
  );
}

function describe(info: TailscaleInfo, pending: boolean | null, confirmed: boolean | null): string {
  if (pending !== null) return pending ? "Turning on…" : "Turning off…";
  if (info.needs_sign_in) return "Signed out. Sign in to Tailscale in Desktop Mode.";
  const connected = confirmed ?? info.connected;
  return connected ? "Connected. Used to wake your PCs from anywhere." : "Off";
}
