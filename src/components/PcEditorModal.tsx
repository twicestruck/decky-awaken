import {
  ConfirmModal,
  DialogBody,
  DialogButton,
  DialogButtonPrimary,
  DialogControlsSection,
  DialogControlsSectionHeader,
  DialogFooter,
  DialogHeader,
  DropdownItem,
  DropdownOption,
  Field,
  Focusable,
  ModalRoot,
  showModal,
  TextField,
  ToggleField,
} from "@decky/ui";
import { ReactNode, useEffect, useRef, useState } from "react";

import {
  errorMessage,
  findDetails,
  FormField,
  Pc,
  PcInput,
  getTailscale,
  removePc,
  savePc,
  setTailscale as setTailscaleOn,
  TailscaleInfo,
  withTimeout,
} from "../backend";
import { buttonRowStyle, colors, errorStyle } from "./styles";

interface PcEditorModalProps {
  /** The PC to edit; omit to add a new one. */
  pc?: Pc;
  /** Details to start a new PC with, e.g. from the network search. */
  draft?: Partial<PcInput>;
  /** Another device answers at this PC's fixed IP address. */
  macMismatch?: boolean;
  onChanged: () => void;
  /** Injected by showModal(). */
  closeModal?: () => void;
}

type Errors = Partial<Record<FormField, string>>;
type Busy = "saving" | "finding" | "tailscale" | "removing" | null;

// Turning Tailscale on is the slowest action: connecting, then waiting for it.
const ACTION_TIMEOUT_MS = 60_000;

/** Dialog for adding a PC or changing a saved one, in three short groups. */
export function PcEditorModal({ pc, draft, macMismatch, onChanged, closeModal }: PcEditorModalProps) {
  const start = { ...draft, ...pc };
  const [name, setName] = useState(start.name ?? "");
  const [hostname, setHostname] = useState(start.hostname ?? "");
  const [mac, setMac] = useState(start.mac ?? "");
  const [useAddress, setUseAddress] = useState(!!start.address);
  const [address, setAddress] = useState(start.address ?? "");
  const [relay, setRelay] = useState<Choice>({
    id: start.relay_id ?? null,
    name: start.relay_name ?? null,
  });
  const [tailscale, setTailscale] = useState<TailscaleInfo | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [saveFailed, setSaveFailed] = useState(false);
  const [found, setFound] = useState<{ text: string; warn: boolean } | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  // Once pressed, the Turn on Tailscale button stays (as "Tailscale is on"),
  // so the button that has gamepad focus never disappears.
  const [turnedOn, setTurnedOn] = useState(false);
  // The MAC warning stops applying once Find details has filled in the MAC.
  const [showMismatch, setShowMismatch] = useState(!!macMismatch);
  const busyRef = useRef(false);
  const closed = useRef(false);

  const loadTailscale = () =>
    getTailscale()
      .then(setTailscale)
      .catch(() =>
        setTailscale({ installed: false, connected: false, needs_sign_in: false, devices: [] }),
      );

  useEffect(() => {
    void loadTailscale();
  }, []);

  const close = () => {
    if (closed.current) return;
    closed.current = true;
    closeModal?.();
  };

  // Runs one backend action at a time. Repeat presses are ignored rather than
  // disabling the buttons, which would move gamepad focus away from them.
  const runExclusive = async (action: Exclude<Busy, null>, task: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(action);
    setErrors({});
    setSaveFailed(false);
    try {
      await withTimeout(task(), ACTION_TIMEOUT_MS, "Awaken didn't answer in time. Try again.");
    } catch (error) {
      setErrors({ general: errorMessage(error) });
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  };

  const save = () =>
    runExclusive("saving", async () => {
      const result = await savePc({
        id: pc?.id,
        name,
        mac,
        hostname,
        address: useAddress ? address : "",
        relay_id: relay.id,
        // The device's current name, in case it was renamed in Tailscale.
        relay_name: tailscale?.devices.find((device) => device.id === relay.id)?.name ?? relay.name,
      });
      if (result.ok) {
        onChanged();
        close();
      } else {
        setErrors({ [result.field]: result.error });
        setSaveFailed(true);
      }
    });

  const find = () =>
    runExclusive("finding", async () => {
      setFound(null);
      const before = mac;
      const result = await findDetails(hostname, useAddress ? address : "");
      if (!result.ok) {
        setErrors({ [result.field]: result.error });
        return;
      }
      setMac(result.mac);
      setShowMismatch(false);
      if (!hostname && result.hostname) setHostname(result.hostname);
      if (!name && (result.hostname || hostname)) setName(result.hostname || hostname);
      // A different MAC can mean another device now has the PC's old address.
      const changed = before.trim() !== "" && !sameMac(before, result.mac);
      setFound(
        changed
          ? {
              text: `Found a device at ${result.ip} with a different MAC address. Check it's your PC before saving.`,
              warn: true,
            }
          : { text: `Found at ${result.ip}.`, warn: false },
      );
    });

  // Right here, so choosing a device never sends anyone elsewhere to switch
  // Tailscale on first.
  const turnOnTailscale = () => {
    if (turnedOn) return;
    return runExclusive("tailscale", async () => {
      const result = await setTailscaleOn(true);
      if (!result.ok) {
        setErrors({ relay: result.error });
        return;
      }
      setTurnedOn(true);
      await loadTailscale();
    });
  };

  const remove = () =>
    runExclusive("removing", async () => {
      if (!pc) return;
      if (!(await removePc(pc.id))) throw new Error(`Couldn't remove ${pc.name}. Try again.`);
      onChanged();
      close();
    });

  const confirmRemove = () => {
    if (!pc || busyRef.current) return;
    showModal(
      <ConfirmModal
        strTitle={`Remove ${pc.name}?`}
        strDescription="You can add it again at any time."
        strOKButtonText="Remove"
        bDestructiveWarning
        onOK={() => void remove()}
      />,
    );
  };

  // Based on the saved choice, so choosing "Off" never hides the focused dropdown.
  const showAway = !!tailscale?.installed || !!start.relay_id;
  const tailscaleOff = !!tailscale?.installed && !tailscale.connected;
  const tailscaleNote = tailscaleOff && (
    <span style={{ color: colors.waking }}>
      {tailscale?.needs_sign_in
        ? "Tailscale on this Steam Deck is signed out. Sign in from Desktop Mode to choose devices."
        : "Tailscale on this Steam Deck is off. Turn it on to choose a device."}
    </span>
  );
  const pickFrom = (choice: Choice, id: string | null): Choice => ({
    id,
    name: tailscale?.devices.find((device) => device.id === id)?.name ?? choice.name,
  });

  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>{pc ? `Edit ${pc.name}` : "Add PC"}</DialogHeader>
      <DialogBody>
        <DialogControlsSection>
          <DialogControlsSectionHeader>PC</DialogControlsSectionHeader>
          <TextField
            label="Name"
            placeholder="Gaming PC"
            value={name}
            onChange={(event) => setName(event.target.value)}
            description={errors.name && <ErrorText>{errors.name}</ErrorText>}
          />
        </DialogControlsSection>

        <DialogControlsSection>
          <DialogControlsSectionHeader>Network</DialogControlsSectionHeader>
          <TextField
            label="Device name"
            placeholder="DESKTOP-ABC1234"
            value={hostname}
            onChange={(event) => setHostname(event.target.value)}
            description={
              errors.hostname ? (
                <ErrorText>{errors.hostname}</ErrorText>
              ) : (
                "The PC's name on your network. In Windows: Settings › System › About."
              )
            }
          />
          <TextField
            label="MAC address"
            placeholder="1A:2B:3C:4D:5E:6F"
            value={mac}
            onChange={(event) => setMac(event.target.value)}
            description={macDescription(errors.mac, showMismatch)}
          />
          <Field
            description={
              found ? (
                <span style={{ color: found.warn ? colors.waking : colors.online }}>
                  {found.text}
                </span>
              ) : (
                "With the PC on, fills in the MAC address."
              )
            }
            bottomSeparator="none"
          >
            <DialogButton onClick={find}>
              {busy === "finding" ? "Looking…" : "Find details"}
            </DialogButton>
          </Field>
          <ToggleField
            label="Use a fixed IP address"
            description="Only needed if your PC doesn't answer to its device name."
            checked={useAddress}
            onChange={setUseAddress}
          />
          {useAddress && (
            <TextField
              label="IP address"
              placeholder="192.168.1.20"
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              description={errors.address && <ErrorText>{errors.address}</ErrorText>}
            />
          )}
        </DialogControlsSection>

        {showAway && (
          <DialogControlsSection>
            <DialogControlsSectionHeader>Away from home</DialogControlsSectionHeader>
            <DropdownItem
              label="Wake through"
              description={
                errors.relay ? (
                  <ErrorText>{errors.relay}</ErrorText>
                ) : (
                  tailscaleNote ||
                  "An always-on Tailscale device at home, like your router, wakes this PC " +
                    "when you're away."
                )
              }
              rgOptions={deviceOptions(tailscale, relay)}
              selectedOption={relay.id}
              onChange={(option) => setRelay(pickFrom(relay, option.data))}
            />
            {((tailscaleOff && !tailscale?.needs_sign_in) || turnedOn) && (
              <Field bottomSeparator="none">
                <DialogButton onClick={turnOnTailscale}>
                  {busy === "tailscale"
                    ? "Turning on…"
                    : turnedOn
                      ? "Tailscale is on"
                      : "Turn on Tailscale"}
                </DialogButton>
              </Field>
            )}
          </DialogControlsSection>
        )}

        {errors.general && <ErrorText>{errors.general}</ErrorText>}
        {saveFailed && !errors.general && (
          // Save sits at the bottom; this keeps a problem further up from going unnoticed.
          <ErrorText>Couldn't save yet. Check the highlighted details above.</ErrorText>
        )}
      </DialogBody>
      <DialogFooter>
        <Focusable flow-children="horizontal" style={buttonRowStyle}>
          {pc && (
            <DialogButton style={{ flex: 1 }} onClick={confirmRemove}>
              {busy === "removing" ? "Removing…" : "Remove"}
            </DialogButton>
          )}
          <DialogButton style={{ flex: 1 }} onClick={close}>
            Cancel
          </DialogButton>
          <DialogButtonPrimary style={{ flex: 1 }} onClick={save}>
            {busy === "saving" ? "Saving…" : "Save"}
          </DialogButtonPrimary>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

function macDescription(error: string | undefined, mismatch: boolean | undefined): ReactNode {
  if (error) return <ErrorText>{error}</ErrorText>;
  if (mismatch) {
    return (
      <span style={{ color: colors.waking }}>
        A different device answers at this PC's IP address, so the PC's address has probably
        changed. Check it in your router, or turn off Use a fixed IP address if the PC answers to
        its device name.
      </span>
    );
  }
  return "Filled in for you by Find details.";
}

/** Whether two MAC addresses are the same, ignoring case and separators. */
function sameMac(a: string, b: string): boolean {
  const plain = (mac: string) => mac.replace(/[^0-9a-f]/gi, "").toUpperCase();
  return plain(a) === plain(b);
}

/** A Tailscale device chosen in a dropdown, or none. */
interface Choice {
  id: string | null;
  name: string | null;
}

function deviceOptions(tailscale: TailscaleInfo | null, chosen: Choice): DropdownOption[] {
  const devices = tailscale?.devices ?? [];
  const options: DropdownOption[] = [
    { data: null, label: "Off" },
    ...devices.map((device) => ({
      data: device.id,
      label: device.online ? device.name : `${device.name} (offline)`,
    })),
  ];
  // Keep a saved choice visible even when Tailscale can't list it right now.
  if (chosen.id && !devices.some((device) => device.id === chosen.id)) {
    const name = chosen.name ?? "Saved device";
    options.push({ data: chosen.id, label: tailscale?.connected ? `${name} (not found)` : name });
  }
  return options;
}

function ErrorText({ children }: { children: ReactNode }) {
  return <span style={errorStyle}>{children}</span>;
}
