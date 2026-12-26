import React from "react";
import { definePlugin } from "@decky/api";
import { staticClasses } from "@decky/ui";
import { BrightnessIcon } from "./components/BrightnessIcon";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { PluginPanel } from "./components/PluginPanel";
import { installQAMQuickSettingsPatch } from "./patches/qamQuickSettingsPatch";
import { brightnessStore } from "./store";

export default definePlugin(() => {
  void brightnessStore.init();
  const qamPatch = installQAMQuickSettingsPatch();

  return {
    name: "Decky Brightness Control",
    titleView: (
      <div className={staticClasses.Title}>Decky Brightness Control</div>
    ),
    content: (
      <ErrorBoundary>
        <PluginPanel />
      </ErrorBoundary>
    ),
    icon: <BrightnessIcon size="1.2em" />,
    onDismantle() {
      qamPatch.unpatch();
      brightnessStore.dispose();
    },
  };
});
