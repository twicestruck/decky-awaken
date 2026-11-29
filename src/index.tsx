import { addEventListener, definePlugin, removeEventListener, toaster } from "@decky/api";
import { staticClasses } from "@decky/ui";
import { FaPowerOff } from "react-icons/fa";

import { WAKE_FINISHED_EVENT, WakeFinishedArgs } from "./backend";
import { Content } from "./components/Content";

export default definePlugin(() => {
  // Registered here rather than in a component so the toast still appears
  // after the user closes the Quick Access Menu.
  const onWakeFinished = addEventListener<WakeFinishedArgs>(
    WAKE_FINISHED_EVENT,
    (_pcId, pcName, online) => {
      toaster.toast(
        online
          ? { title: `${pcName} is on`, body: "It's ready to use." }
          : {
              title: `${pcName} didn't turn on`,
              body: "Open Awaken and check the setup guide.",
            },
      );
    },
  );

  return {
    name: "Awaken",
    titleView: <div className={staticClasses.Title}>Awaken</div>,
    content: <Content />,
    icon: <FaPowerOff />,
    onDismount() {
      removeEventListener(WAKE_FINISHED_EVENT, onWakeFinished);
    },
  };
});
