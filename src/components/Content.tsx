import { useQuickAccessVisible } from "@decky/api";
import { ButtonItem, PanelSection, PanelSectionRow, showModal } from "@decky/ui";
import { useCallback, useEffect, useState } from "react";

import { errorMessage, listPcs, Pc } from "../backend";
import { useStatuses } from "../hooks/useStatuses";
import { PcEditorModal } from "./PcEditorModal";
import { PcRow } from "./PcRow";
import { SetupGuideModal } from "./SetupGuideModal";
import { hintStyle } from "./styles";

// Decky Loader versions that only offer plugin API v1 don't provide this hook.
// There, treat the menu as always visible while the plugin page is open.
const useMenuVisible: () => boolean = useQuickAccessVisible ?? (() => true);

/** The plugin's page in the Quick Access Menu. */
export function Content() {
  const [pcs, setPcs] = useState<Pc[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const visible = useMenuVisible();
  const { statuses, refresh: refreshStatuses } = useStatuses(visible && !!pcs?.length);

  const loadPcs = useCallback(async () => {
    try {
      setPcs(await listPcs());
      setLoadError(null);
    } catch (error) {
      setLoadError(errorMessage(error));
    }
  }, []);

  useEffect(() => {
    void loadPcs();
  }, [loadPcs]);

  const onPcsChanged = useCallback(async () => {
    await loadPcs();
    void refreshStatuses();
  }, [loadPcs, refreshStatuses]);

  const openEditor = (pc?: Pc) =>
    showModal(
      <PcEditorModal
        pc={pc}
        macMismatch={pc ? statuses[pc.id]?.mac_mismatch === true : false}
        onChanged={onPcsChanged}
      />,
    );
  const openGuide = () => showModal(<SetupGuideModal />);

  if (loadError) {
    return (
      <PanelSection>
        <PanelSectionRow>
          <div style={hintStyle}>Couldn't load your PCs: {loadError}</div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => void loadPcs()}>
            Try again
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  if (pcs === null) return null; // Loading takes a moment at most.

  return (
    <>
      {pcs.length > 0 ? (
        <PanelSection title={pcs.length > 1 ? "Your PCs" : "Your PC"}>
          {pcs.map((pc) => (
            <PcRow
              key={pc.id}
              pc={pc}
              status={statuses[pc.id]}
              onEdit={() => openEditor(pc)}
              onWakeSent={refreshStatuses}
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
          <ButtonItem layout="below" onClick={() => openEditor()}>
            Add PC
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={openGuide}>
            Setup guide
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}
