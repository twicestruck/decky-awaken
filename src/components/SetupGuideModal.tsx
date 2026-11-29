import {
  DialogBody,
  DialogButtonPrimary,
  DialogFooter,
  DialogHeader,
  ModalRoot,
} from "@decky/ui";

import { hintStyle } from "./styles";

interface SetupGuideModalProps {
  /** Injected by showModal(). */
  closeModal?: () => void;
}

/** Short checklist for switching on Wake-on-LAN. docs/pc-setup.md has the full guide. */
export function SetupGuideModal({ closeModal }: SetupGuideModalProps) {
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>Set up your PC</DialogHeader>
      <DialogBody>
        <p style={{ ...hintStyle, marginTop: 0 }}>
          Wake-on-LAN is built into most PCs. It only needs switching on; there's nothing to
          install.
        </p>
        <ol style={{ margin: 0, paddingLeft: "20px", lineHeight: 1.45 }}>
          <li>
            <b>Use a network cable.</b> Most PCs can only be woken over Ethernet, not Wi-Fi.
          </li>
          <li>
            <b>BIOS/UEFI:</b> turn on "Wake on LAN" (also called "Power On By PCI-E" or "Resume by
            LAN"). Turn off "ErP" if you have it.
          </li>
          <li>
            <b>Windows:</b> in Device Manager, open your Ethernet adapter's properties. Under Power
            Management, tick "Allow this device to wake the computer" and "Only allow a magic
            packet". Under Advanced, set "Wake on Magic Packet" to Enabled.
          </li>
          <li>
            <b>To wake it from shut down,</b> turn off Fast startup in Control Panel › Power Options
            › Choose what the power buttons do.
          </li>
          <li>
            <b>Add it in Awaken:</b> with the PC on, select Add PC and pick it from the list.
          </li>
        </ol>
        <p style={{ ...hintStyle, marginBottom: 0 }}>
          To wake your PC when you're away from home, you also need Tailscale on your Steam Deck
          and an always-on Tailscale device at home, such as your router.
        </p>
        <p style={{ ...hintStyle, marginBottom: 0 }}>
          Full guide, with settings for each PC brand: github.com/twicestruck/decky-awaken
        </p>
      </DialogBody>
      <DialogFooter>
        <DialogButtonPrimary onClick={closeModal}>Got it</DialogButtonPrimary>
      </DialogFooter>
    </ModalRoot>
  );
}
