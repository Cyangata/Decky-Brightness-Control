import React from "react";
import { ButtonItem, PanelSection, PanelSectionRow, SliderField } from "@decky/ui";
import { getNativeBrightnessSectionTitle, getStrings } from "../i18n";
import { brightnessStore, clampSliderValue, useBrightnessStore } from "../store";
import { DEFAULT_SETTINGS } from "../types";
import { BrightnessIcon } from "./BrightnessIcon";

/**
 * Brightness section injected directly above the native Audio (Volume & Mic)
 * sliders in Steam's Quick Access Menu Quick Settings tab.
 */
export const QAMBrightnessSection: React.FC = () => {
  const { status, refreshing, unmounted } = useBrightnessStore();
  const [nativeBrightnessPresent, setNativeBrightnessPresent] = React.useState(false);
  const markerRef = React.useRef<HTMLSpanElement | null>(null);

  const settings = status?.settings ?? DEFAULT_SETTINGS;
  const strings = getStrings();
  const sectionTitle = getNativeBrightnessSectionTitle();

  // Refresh displays automatically if stale when the Quick Settings tab opens
  React.useEffect(() => {
    if (!unmounted) {
      brightnessStore.refreshIfStale();
    }
  }, [unmounted]);

  // Detect whether Steam already rendered a built-in brightness section (never self-locks)
  React.useEffect(() => {
    if (!settings.hide_when_native_brightness) {
      setNativeBrightnessPresent(false);
      return;
    }
    try {
      const marker = markerRef.current;
      const tabPanel = marker?.closest?.('[role="tabpanel"]');
      if (!tabPanel) {
        setNativeBrightnessPresent(false);
        return;
      }
      const ourSection = marker?.closest?.("[data-decky-brightness-section]");
      const expectedTitle = sectionTitle.trim().toLowerCase();
      let foundOther = false;
      const children = Array.from(tabPanel.querySelectorAll("div"));
      for (const el of children) {
        if (ourSection && ourSection.contains(el)) continue;
        if (
          el.childElementCount === 0 &&
          el.textContent &&
          el.textContent.trim().toLowerCase() === expectedTitle
        ) {
          foundOther = true;
          break;
        }
      }
      setNativeBrightnessPresent(foundOther);
    } catch {
      setNativeBrightnessPresent(false);
    }
  }, [settings.hide_when_native_brightness, sectionTitle, status?.displays.length]);

  if (unmounted || !settings.inject_in_qam) {
    return null;
  }

  // Keep zero-height marker mounted when hidden by native brightness so re-checks work
  if (settings.hide_when_native_brightness && nativeBrightnessPresent) {
    return <span ref={markerRef} style={{ display: "none" }} />;
  }

  const activeDisplays = (status?.displays ?? []).filter(
    (d) => d.ddc_supported && d.enabled
  );

  if (activeDisplays.length === 0) {
    if (settings.hide_when_no_displays || !status) {
      return null;
    }
    return (
      <div data-decky-brightness-section="true">
        <span ref={markerRef} style={{ display: "none" }} />
        <PanelSection title={sectionTitle}>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              bottomSeparator="none"
              disabled={refreshing}
              onClick={() => void brightnessStore.refreshDisplays()}
            >
              {refreshing ? strings.scanning : strings.rescanDisplays}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      </div>
    );
  }

  const useUnified = settings.sync_all_displays || activeDisplays.length === 1;
  const rawUnified =
    activeDisplays.length === 1
      ? activeDisplays[0].brightness
      : Math.round(
          activeDisplays.reduce((acc, d) => acc + d.brightness, 0) / activeDisplays.length
        );
  const unifiedValue = clampSliderValue(
    rawUnified,
    settings.min_brightness,
    settings.max_brightness
  );

  return (
    <div data-decky-brightness-section="true">
      <span ref={markerRef} style={{ display: "none" }} />
      <PanelSection title={sectionTitle}>
        {useUnified ? (
          <PanelSectionRow>
            <SliderField
              icon={<BrightnessIcon size="1.25em" />}
              value={unifiedValue}
              min={settings.min_brightness}
              max={settings.max_brightness}
              step={settings.step_size}
              showValue={settings.show_percentage}
              valueSuffix="%"
              bottomSeparator="none"
              onChange={(val: number) => {
                if (activeDisplays.length === 1) {
                  brightnessStore.setDisplayBrightness(activeDisplays[0].bus, val);
                } else {
                  brightnessStore.setAllDisplayBrightness(val);
                }
              }}
            />
          </PanelSectionRow>
        ) : (
          activeDisplays.map((display, idx) => (
            <PanelSectionRow key={display.id}>
              <SliderField
                label={display.name}
                layout="below"
                icon={<BrightnessIcon size="1.15em" />}
                value={clampSliderValue(
                  display.brightness,
                  settings.min_brightness,
                  settings.max_brightness
                )}
                min={settings.min_brightness}
                max={settings.max_brightness}
                step={settings.step_size}
                showValue={settings.show_percentage}
                valueSuffix="%"
                bottomSeparator={idx === activeDisplays.length - 1 ? "none" : "standard"}
                onChange={(val: number) =>
                  brightnessStore.setDisplayBrightness(display.bus, val)
                }
              />
            </PanelSectionRow>
          ))
        )}
      </PanelSection>
    </div>
  );
};
