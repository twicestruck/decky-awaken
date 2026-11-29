import {
  ConfirmModal,
  DialogBody,
  DialogButton,
  DialogButtonPrimary,
  DialogFooter,
  DialogHeader,
  Field,
  Focusable,
  ModalRoot,
  showModal,
  TextField,
} from "@decky/ui";
import { ReactNode, useRef, useState } from "react";

import { detectMac, errorMessage, FormField, Pc, removePc, savePc } from "../backend";
import { buttonRowStyle, colors, errorStyle } from "./styles";

interface PcEditorModalProps {
  /** The PC to edit; omit to add a new one. */
  pc?: Pc;
  /** The device answering at the saved address has a different MAC address. */
  macMismatch?: boolean;
  onChanged: () => void;
  /** Injected by showModal(). */
  closeModal?: () => void;
}

type Errors = Partial<Record<FormField, string>>;

/** Dialog for adding a PC or changing a saved one. */
export function PcEditorModal({ pc, macMismatch, onChanged, closeModal }: PcEditorModalProps) {
  const [name, setName] = useState(pc?.name ?? "");
  const [address, setAddress] = useState(pc?.address ?? "");
  const [mac, setMac] = useState(pc?.mac ?? "");
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState<"saving" | "finding" | null>(null);
  const busyRef = useRef(false);

  const close = () => closeModal?.();

  // Runs one backend action at a time. Repeat presses are ignored rather than
  // disabling the buttons, which would move gamepad focus away from them.
  const runExclusive = async (action: "saving" | "finding", task: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(action);
    setErrors({});
    try {
      await task();
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  };

  const save = () =>
    runExclusive("saving", async () => {
      try {
        const result = await savePc({ id: pc?.id, name, mac, address });
        if (result.ok) {
          onChanged();
          close();
        } else {
          setErrors({ [result.field]: result.error });
        }
      } catch (error) {
        setErrors({ general: errorMessage(error) });
      }
    });

  const findMac = () =>
    runExclusive("finding", async () => {
      try {
        const result = await detectMac(address);
        if (result.ok) setMac(result.mac);
        else setErrors({ mac: result.error });
      } catch (error) {
        setErrors({ mac: errorMessage(error) });
      }
    });

  const confirmRemove = () => {
    if (!pc || busyRef.current) return;
    showModal(
      <ConfirmModal
        strTitle={`Remove ${pc.name}?`}
        strDescription="You can add it again at any time."
        strOKButtonText="Remove"
        bDestructiveWarning
        onOK={async () => {
          try {
            await removePc(pc.id);
          } finally {
            onChanged();
            close();
          }
        }}
      />,
    );
  };

  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>{pc ? `Edit ${pc.name}` : "Add PC"}</DialogHeader>
      <DialogBody>
        <TextField
          label="Name"
          placeholder="Gaming PC"
          value={name}
          onChange={(event) => setName(event.target.value)}
          description={errors.name && <ErrorText>{errors.name}</ErrorText>}
        />
        <TextField
          label="IP address (optional)"
          placeholder="192.168.1.20"
          value={address}
          onChange={(event) => setAddress(event.target.value)}
          description={
            errors.address ? (
              <ErrorText>{errors.address}</ErrorText>
            ) : (
              "Lets Deck WoL show whether the PC is on."
            )
          }
        />
        <TextField
          label="MAC address"
          placeholder="1A:2B:3C:4D:5E:6F"
          value={mac}
          onChange={(event) => setMac(event.target.value)}
          description={
            errors.mac ? (
              <ErrorText>{errors.mac}</ErrorText>
            ) : macMismatch ? (
              <span style={{ color: colors.waking }}>
                The device at this IP address has a different MAC address. With the PC on, use
                "Find MAC address" to check.
              </span>
            ) : (
              "Find it in Windows under Settings › Network & internet › Ethernet."
            )
          }
        />
        <Field
          description="Turn the PC on and enter its IP address first."
          bottomSeparator="none"
        >
          <DialogButton disabled={!address.trim()} onClick={findMac}>
            {busy === "finding" ? "Searching…" : "Find MAC address"}
          </DialogButton>
        </Field>
        {errors.general && <ErrorText>{errors.general}</ErrorText>}
      </DialogBody>
      <DialogFooter>
        <Focusable flow-children="horizontal" style={buttonRowStyle}>
          {pc && (
            <DialogButton style={{ flex: 1 }} onClick={confirmRemove}>
              Remove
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

function ErrorText({ children }: { children: ReactNode }) {
  return <span style={errorStyle}>{children}</span>;
}
