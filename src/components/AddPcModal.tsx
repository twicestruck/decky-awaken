import {
  DialogBody,
  DialogButton,
  DialogButtonPrimary,
  DialogFooter,
  DialogHeader,
  Focusable,
  ModalRoot,
  SteamSpinner,
} from "@decky/ui";
import { useEffect, useRef, useState } from "react";

import { errorMessage, FoundDevice, PcInput, searchNetwork, withTimeout } from "../backend";
import { buttonRowStyle, colors, errorStyle, hintStyle } from "./styles";

interface AddPcModalProps {
  /** Opens the PC editor, prefilled with the picked device or empty for manual entry. */
  onContinue: (draft?: Partial<PcInput>) => void;
  /** Injected by showModal(). */
  closeModal?: () => void;
}

// Searching takes a few seconds; a network with many devices takes longer.
const SEARCH_TIMEOUT_MS = 60_000;

type Search =
  | { kind: "searching" }
  | { kind: "done"; devices: FoundDevice[] }
  | { kind: "failed"; message: string };

/** First step of adding a PC: find it on the network instead of typing its details. */
export function AddPcModal({ onContinue, closeModal }: AddPcModalProps) {
  const [search, setSearch] = useState<Search>({ kind: "searching" });
  const [showAll, setShowAll] = useState(false);
  const searching = useRef(false);

  const runSearch = async () => {
    if (searching.current) return;
    searching.current = true;
    setSearch({ kind: "searching" });
    try {
      const result = await withTimeout(
        searchNetwork(),
        SEARCH_TIMEOUT_MS,
        "The search took too long. Try again.",
      );
      setSearch(
        result.ok
          ? { kind: "done", devices: result.devices }
          : { kind: "failed", message: result.error },
      );
    } catch (error) {
      setSearch({ kind: "failed", message: errorMessage(error) });
    } finally {
      searching.current = false;
    }
  };

  useEffect(() => {
    void runSearch();
  }, []);

  const continueWith = (draft?: Partial<PcInput>) => {
    closeModal?.();
    onContinue(draft);
  };

  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>Add PC</DialogHeader>
      <DialogBody>
        <p style={{ ...hintStyle, marginTop: 0 }}>
          Turn your PC on. Awaken looks for it on your network.
        </p>
        {search.kind === "searching" && (
          // Steam's spinner draws at its own size, so it sits centred above the
          // text, the way Steam lays out its own loading screens.
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: "12px",
              padding: "8px 0",
            }}
          >
            <SteamSpinner background="transparent" />
            <span style={hintStyle}>Searching your network…</span>
          </div>
        )}
        {search.kind === "failed" && <p style={errorStyle}>{search.message}</p>}
        {search.kind === "done" && (
          <DeviceList
            devices={search.devices}
            showAll={showAll}
            onShowAll={() => setShowAll((shown) => !shown)}
            onPick={(device) => continueWith(draftFor(device))}
          />
        )}
      </DialogBody>
      <DialogFooter>
        <Focusable flow-children="horizontal" style={buttonRowStyle}>
          <DialogButton style={{ flex: 1 }} onClick={() => continueWith()}>
            Enter manually
          </DialogButton>
          <DialogButtonPrimary style={{ flex: 1 }} onClick={runSearch}>
            {search.kind === "searching" ? "Searching…" : "Search again"}
          </DialogButtonPrimary>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

interface DeviceListProps {
  devices: FoundDevice[];
  showAll: boolean;
  /** Switches between named devices only and all devices. */
  onShowAll: () => void;
  onPick: (device: FoundDevice) => void;
}

function DeviceList({ devices, showAll, onShowAll, onPick }: DeviceListProps) {
  // Devices without a name are usually phones, TVs and smart plugs.
  const named = devices.filter((device) => device.name);
  // PCs already in Awaken can't be added twice, so they're listed last and
  // can't be picked (the D-pad skips them).
  const listed = showAll || named.length === 0 ? devices : named;
  const shown = [...listed.filter((device) => !device.saved), ...listed.filter((d) => d.saved)];
  const unnamed = devices.length - named.length;

  if (devices.length === 0) {
    return (
      <p style={hintStyle}>
        No devices answered. Check that the PC is on and on the same network as your Steam Deck,
        or enter its details manually.
      </p>
    );
  }

  return (
    <Focusable style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
      {shown.map((device) =>
        device.saved ? (
          <div key={`${device.ip}-${device.mac}`} style={{ padding: "8px 14px", opacity: 0.6 }}>
            <DeviceDetails device={device} />
          </div>
        ) : (
          <DialogButton
            key={`${device.ip}-${device.mac}`}
            style={{ textAlign: "left", padding: "8px 14px" }}
            onClick={() => onPick(device)}
          >
            <DeviceDetails device={device} />
          </DialogButton>
        ),
      )}
      {named.length > 0 && unnamed > 0 && (
        // Stays in place after pressing (as "Show fewer"), so gamepad focus isn't lost.
        <DialogButton style={{ padding: "8px 14px" }} onClick={onShowAll}>
          {showAll
            ? "Show fewer devices"
            : `Show ${unnamed} more ${unnamed === 1 ? "device" : "devices"}`}
        </DialogButton>
      )}
    </Focusable>
  );
}

function DeviceDetails({ device }: { device: FoundDevice }) {
  return (
    <>
      <div>{device.name ?? "Unnamed device"}</div>
      <div style={{ ...hintStyle, fontSize: "12px" }}>
        {device.ip} · {device.mac}
        {device.saved && <span style={{ color: colors.online }}> · Already added</span>}
      </div>
    </>
  );
}

/** Prefill the editor from a found device. */
function draftFor(device: FoundDevice): Partial<PcInput> {
  // A PC that answers to its name is saved by name, so a new IP address
  // doesn't matter. Others are saved by their current IP address.
  return {
    name: device.name ?? "",
    mac: device.mac,
    hostname: device.answers_to_name && device.name ? device.name : "",
    address: device.answers_to_name ? "" : device.ip,
  };
}
