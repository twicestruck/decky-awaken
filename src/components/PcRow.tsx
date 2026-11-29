import { toaster } from "@decky/api";
import { DialogButton, Field, Focusable, PanelSectionRow } from "@decky/ui";
import { useRef, useState } from "react";
import { FaCog } from "react-icons/fa";

import { errorMessage, Pc, PcStatus, wakePc } from "../backend";
import { buttonRowStyle, colors, stateColors } from "./styles";

interface PcRowProps {
  pc: Pc;
  /** Undefined until the first status check finishes. */
  status?: PcStatus;
  onEdit: () => void;
  onWakeSent: () => void;
}

export function PcRow({ pc, status, onEdit, onWakeSent }: PcRowProps) {
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);

  const wake = async () => {
    // Ignore repeat presses instead of disabling the button, which would
    // move gamepad focus away from it.
    if (sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    try {
      const result = await wakePc(pc.id);
      if (!result.ok) {
        toaster.toast({ title: `Couldn't wake ${pc.name}`, body: result.error });
      } else if (!result.watching) {
        toaster.toast({
          title: `Wake signal sent to ${pc.name}`,
          body: "Add its IP address to see when it's on.",
        });
      }
      onWakeSent();
    } catch (error) {
      toaster.toast({ title: `Couldn't wake ${pc.name}`, body: errorMessage(error) });
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  };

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
          description={<StatusText status={status} />}
          focusable={false}
          bottomSeparator="none"
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <Focusable flow-children="horizontal" style={{ ...buttonRowStyle, paddingBottom: "12px" }}>
          <DialogButton style={{ flex: 1, minWidth: 0 }} onClick={wake}>
            {sending ? "Sending…" : "Wake up"}
          </DialogButton>
          <DialogButton
            style={{ flex: "0 0 48px", minWidth: 0, padding: 0 }}
            onClick={onEdit}
          >
            <FaCog style={{ verticalAlign: "middle" }} />
          </DialogButton>
        </Focusable>
      </PanelSectionRow>
    </>
  );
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

function StatusText({ status }: { status?: PcStatus }) {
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
      return <>Waking up…</>;
    case "offline":
      return <>Offline</>;
    case "unknown":
      return <>Add its IP address to see if it's on</>;
  }
}
