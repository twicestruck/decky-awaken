import { useQuickAccessVisible as useLoaderQuickAccessVisible } from "@decky/api";
import {
  ButtonItem,
  PanelSection,
  PanelSectionRow,
  showModal,
  useQuickAccessVisible as useLibraryQuickAccessVisible,
} from "@decky/ui";
import { useCallback, useEffect, useState } from "react";

import { errorMessage, listPcs, Pc, PcInput, withTimeout } from "../backend";
import { useStatuses } from "../hooks/useStatuses";
import { useTailscale } from "../hooks/useTailscale";
import { AddPcModal } from "./AddPcModal";
import { PcEditorModal } from "./PcEditorModal";
import { PcRow } from "./PcRow";
import { SetupGuideModal } from "./SetupGuideModal";
import { TailscaleToggle } from "./TailscaleToggle";
import { hintStyle } from "./styles";

// Decky Loader versions that only offer plugin API v1 don't provide the
// loader's hook; the UI library's version watches the menu itself instead.
const useMenuVisible: () => boolean = useLoaderQuickAccessVisible ?? useLibraryQuickAccessVisible;

const LOAD_TIMEOUT_MS = 10_000;
const NOT_RESPONDING =
  "Awaken's background service isn't responding. In Decky's settings, open Plugins and " +
  "reload Awaken, or restart your Steam Deck.";

/** The plugin's page in the Quick Access Menu. */
export function Content() {
  const [pcs, setPcs] = useState<Pc[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const visible = useMenuVisible();
  const {
    statuses,
    failing: statusesFailing,
    refresh: refreshStatuses,
  } = useStatuses(visible && !!pcs?.length);
  // The Tailscale toggle is only for people who wake a PC through Tailscale,
  // so Tailscale isn't checked at all otherwise.
  const usesTailscale = !!pcs?.some((pc) => pc.relay_id);
  const { info: tailscale, refresh: refreshTailscale } = useTailscale(visible && usesTailscale);

  // Waking can turn Tailscale on, and switching Tailscale changes the status
  // shown while away, so both are checked again after either.
  const refreshAll = useCallback(async () => {
    await Promise.all([refreshStatuses(), refreshTailscale()]);
  }, [refreshStatuses, refreshTailscale]);

  const loadPcs = useCallback(async () => {
    try {
      setPcs(await withTimeout(listPcs(), LOAD_TIMEOUT_MS, NOT_RESPONDING));
      setLoadError(null);
    } catch (error) {
      setLoadError(errorMessage(error));
    }
  }, []);

  // Keeps the error and its button on screen while retrying, so gamepad
  // focus stays on the button.
  const retry = async () => {
    if (retrying) return;
    setRetrying(true);
    await loadPcs();
    setRetrying(false);
  };

  useEffect(() => {
    void loadPcs();
  }, [loadPcs]);

  const onPcsChanged = useCallback(async () => {
    await loadPcs();
    void refreshStatuses();
  }, [loadPcs, refreshStatuses]);

  const openEditor = (pc?: Pc, draft?: Partial<PcInput>) =>
    showModal(
      <PcEditorModal
        pc={pc}
        draft={draft}
        macMismatch={pc ? statuses[pc.id]?.mac_mismatch === true : false}
        onChanged={onPcsChanged}
      />,
    );
  const openAdd = () =>
    showModal(<AddPcModal onContinue={(draft) => openEditor(undefined, draft)} />);
  const openGuide = () => showModal(<SetupGuideModal />);

  if (loadError) {
    return (
      <PanelSection>
        <PanelSectionRow>
          <div style={hintStyle}>Couldn't load your PCs. {loadError}</div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => void retry()}>
            {retrying ? "Trying again…" : "Try again"}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  if (pcs === null) {
    return (
      <PanelSection>
        <PanelSectionRow>
          <div style={hintStyle}>Loading…</div>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  return (
    <>
      {pcs.length > 0 ? (
        <PanelSection title={pcs.length > 1 ? "Your PCs" : "Your PC"}>
          {statusesFailing && (
            <PanelSectionRow>
              <div style={hintStyle}>Couldn't check your PCs. {NOT_RESPONDING}</div>
            </PanelSectionRow>
          )}
          {pcs.map((pc) => (
            <PcRow
              key={pc.id}
              pc={pc}
              status={statuses[pc.id]}
              onEdit={() => openEditor(pc)}
              onStatusChanged={refreshAll}
            />
          ))}
        </PanelSection>
      ) : (
        <PanelSection>
          <PanelSectionRow>
            <div style={hintStyle}>
              Add your PC to wake it up from here. It just needs Wake-on-LAN switched on; there's
              nothing to install on it.
            </div>
          </PanelSectionRow>
        </PanelSection>
      )}

      <PanelSection>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={openAdd}>
            Add PC
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={openGuide}>
            Setup guide
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      {/* Last, so it appearing after each check never moves the buttons above. */}
      {usesTailscale && tailscale?.installed && (
        <TailscaleToggle info={tailscale} onChanged={refreshAll} />
      )}
    </>
  );
}
