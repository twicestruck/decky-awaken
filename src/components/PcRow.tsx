import { toaster } from "@decky/api";
import { DialogButton, Field, Focusable, PanelSectionRow } from "@decky/ui";
import { useEffect, useRef, useState } from "react";
import { FaCog } from "react-icons/fa";

import { cancelWake, errorMessage, Pc, PcStatus, wakePc, withTimeout } from "../backend";
import { buttonRowStyle, colors, stateColors } from "./styles";

// Waking from away can take a while: turning Tailscale on, then asking the
// device at home. Past this, the button is freed again.
const WAKE_TIMEOUT_MS = 60_000;
const NO_ANSWER = "Awaken didn't answer in time. Try again.";
const GUIDE_URL = "github.com/twicestruck/decky-awaken";

interface PcRowProps {
  pc: Pc;
  /** Undefined until the first status check finishes. */
  status?: PcStatus;
  onEdit: () => void;
  /** Called after waking or stopping; settles once the new status is in. */
  onStatusChanged: () => Promise<void>;
}

export function PcRow({ pc, status, onEdit, onStatusChanged }: PcRowProps) {
  const [busy, setBusy] = useState(false);
  const [justSent, setJustSent] = useState(false);
  const busyRef = useRef(false);
  const waking = status?.state === "waking";

  // One handler for both jobs of the button. While waiting for the PC it
  // stops the wait instead of sending again, and repeat presses are ignored
  // rather than disabling the button, which would move gamepad focus away.
  const onPress = async () => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      if (waking) {
        try {
          await withTimeout(cancelWake(pc.id), WAKE_TIMEOUT_MS, NO_ANSWER);
        } catch (error) {
          toaster.toast({ title: "Couldn't stop waiting", body: errorMessage(error) });
        }
      } else {
        const result = await withTimeout(wakePc(pc.id), WAKE_TIMEOUT_MS, NO_ANSWER);
        // Awaken turns Tailscale on by itself to wake from away; always say so.
        const turnedOn = result.tailscale_turned_on ? "Tailscale on this Steam Deck was turned on. " : "";
        if (!result.ok) {
          toaster.toast({ title: `Couldn't wake ${pc.name}`, body: turnedOn + result.error });
        } else if (result.away) {
          toaster.toast({
            title: "You're away from home",
            body: `Waking ${pc.name} from here needs Tailscale. See "Wake your PC from anywhere" at ${GUIDE_URL}.`,
          });
        } else if (result.relay_name) {
          toaster.toast({
            title: `Woke ${pc.name} through ${result.relay_name}`,
            body: turnedOn + "While you're away, Awaken can't see when it's on.",
          });
        } else if (!result.watching) {
          setJustSent(true);
          toaster.toast({
            title: `Wake signal sent to ${pc.name}`,
            body: "Add its device name to see when it's on.",
          });
        }
      }
      // Keep the button as it is until the new status is in, so it goes
      // straight from "Sending…" to "Stop waiting".
      await onStatusChanged();
    } catch (error) {
      toaster.toast({ title: `Couldn't wake ${pc.name}`, body: errorMessage(error) });
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!justSent) return;
    const timer = window.setTimeout(() => setJustSent(false), 3000);
    return () => window.clearTimeout(timer);
  }, [justSent]);

  return (
    <>
      <PanelSectionRow>
        <Field
          label={
            <span style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              <StatusDot color={status ? stateColors[status.state] : colors.inactive} />
              {pc.name}
            </span>
          }
          description={<StatusText pc={pc} status={status} />}
          focusable={false}
          bottomSeparator="none"
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <Focusable flow-children="horizontal" style={{ ...buttonRowStyle, paddingBottom: "12px" }}>
          <DialogButton style={{ flex: 1, minWidth: 0 }} onClick={onPress}>
            {buttonLabel(waking, busy, justSent)}
          </DialogButton>
          <DialogButton style={{ flex: "0 0 48px", minWidth: 0, padding: 0 }} onClick={onEdit}>
            <FaCog style={{ verticalAlign: "middle" }} />
          </DialogButton>
        </Focusable>
      </PanelSectionRow>
    </>
  );
}

function buttonLabel(waking: boolean, busy: boolean, justSent: boolean): string {
  if (waking) return busy ? "Stopping…" : "Stop waiting";
  if (busy) return "Sending…";
  return justSent ? "Sent" : "Wake up";
}

function StatusDot({ color }: { color: string }) {
  return (
    <span
      style={{
        width: "10px",
        height: "10px",
        borderRadius: "50%",
        flexShrink: 0,
        backgroundColor: color,
        boxShadow: `0 0 6px ${color}`,
      }}
    />
  );
}

function StatusText({ pc, status }: { pc: Pc; status?: PcStatus }) {
  if (!status) return <>Checking…</>;

  switch (status.state) {
    case "online":
      return (
        <>
          Online
          {status.mac_mismatch && (
            <div style={{ color: colors.waking }}>
              A device with a different MAC address answered. Check this PC's settings.
            </div>
          )}
        </>
      );
    case "waking":
      return <Countdown secondsLeft={status.seconds_left ?? 0} />;
    case "offline":
      return status.reason === "unresolved" ? (
        <>
          Offline
          <div>Can't find {pc.address} on your network. Check its address in the settings.</div>
        </>
      ) : (
        <>Offline</>
      );
    case "away":
      return (
        <>
          Away from home
          {status.reason === "tailscale_off" && pc.relay_id && (
            <div>Tailscale is off. It turns on when you wake the PC.</div>
          )}
          {status.reason === "tailscale_missing" && pc.relay_id && (
            <div style={{ color: colors.waking }}>
              Tailscale isn't installed on this Steam Deck, so it can't wake this PC from here.
            </div>
          )}
          {status.reason === "tailscale_sign_in" && (
            <div style={{ color: colors.waking }}>
              Tailscale is signed out. Sign in from Desktop Mode.
            </div>
          )}
          {!status.reason && status.relay_online !== false && pc.relay_name && (
            <div>Can wake through {pc.relay_name}</div>
          )}
          <RelayWarning pc={pc} status={status} />
        </>
      );
    case "no_network":
      return status.reason === "diverted" ? (
        <>
          Can't reach your home network
          <div>A VPN or Tailscale exit node is taking its traffic. Allow LAN access for it, or turn it off at home.</div>
        </>
      ) : (
        <>Steam Deck isn't connected to a network</>
      );
    case "unknown":
      return <>Add its device name to see if it's on</>;
  }
}

/** Away from home: warn when the device that wakes the PC can't be reached. */
function RelayWarning({ pc, status }: { pc: Pc; status: PcStatus }) {
  if (status.relay_online !== false || !pc.relay_name) return null;
  return (
    <div style={{ color: colors.waking }}>
      {status.relay_missing
        ? `${pc.relay_name} isn't in your Tailscale account anymore. Choose it again in this PC's settings.`
        : `${pc.relay_name} is offline in Tailscale, so it can't wake this PC.`}
    </div>
  );
}

/** "Waking up… 1:24 left", counting down between status checks. */
function Countdown({ secondsLeft }: { secondsLeft: number }) {
  const [deadline, setDeadline] = useState(() => Date.now() + secondsLeft * 1000);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => setDeadline(Date.now() + secondsLeft * 1000), [secondsLeft]);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const left = Math.max(0, Math.ceil((deadline - now) / 1000));
  const minutes = Math.floor(left / 60);
  const seconds = String(left % 60).padStart(2, "0");
  return (
    <>
      Waking up… {minutes}:{seconds} left
    </>
  );
}
