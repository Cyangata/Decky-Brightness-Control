import React from "react";
import {
  ButtonItem,
  DropdownItem,
  Field,
  PanelSection,
  PanelSectionRow,
  SliderField,
  ToggleField,
} from "@decky/ui";
import { getStrings } from "../i18n";
import { brightnessStore, clampSliderValue, useBrightnessStore } from "../store";
import { DEFAULT_SETTINGS } from "../types";
import { BrightnessIcon } from "./BrightnessIcon";

/**
 * Full configuration, display management, diagnostics, and built-in GitHub Release
 * updater panel inside Decky's plugin list. Also provides direct brightness sliders
 * as a reliable fallback.
 */
export const PluginPanel: React.FC = () => {
  const {
    status,
    loading,
    refreshing,
    patchState,
    lastClientError,
    updateInfo,
    checkingUpdate,
    installingUpdate,
    updateInstallResult,
  } = useBrightnessStore();
  const strings = getStrings();
  const settings = status?.settings ?? DEFAULT_SETTINGS;
  const displays = status?.displays ?? [];

  const stepOptions = [
    { data: 1, label: "1%" },
    { data: 2, label: "2%" },
    { data: 5, label: "5%" },
    { data: 10, label: "10%" },
  ];

  const timingOptions = [
    { data: 0.2, label: strings.timingFast },
    { data: 0.5, label: strings.timingBalanced },
    { data: 1.0, label: strings.timingSafe },
    { data: 1.5, label: strings.timingStrict },
  ];

  const patchStatusText =
    patchState === "patched"
      ? strings.statusActive
      : patchState === "pending"
      ? strings.statusPending
      : strings.statusFallback;

  const ddcSupportedDisplays = displays.filter((d) => d.ddc_supported);

  return (
    <>
      <PanelSection title={strings.externalDisplays}>
        {status && status.backend_mode === "none" && (
          <PanelSectionRow>
            <Field label={strings.ddcutilMissing} description={strings.ddcutilMissingHint} />
          </PanelSectionRow>
        )}

        {(!status || status.backend_mode !== "none") && !loading && displays.length === 0 && (
          <PanelSectionRow>
            <Field label={strings.noDisplaysFound} description={strings.noDisplaysHint} />
          </PanelSectionRow>
        )}

        {ddcSupportedDisplays.map((display) => (
          <PanelSectionRow key={`slider-${display.id}`}>
            <SliderField
              label={display.name}
              description={`${display.drm_connector || `Bus ${display.bus}`} • /dev/i2c-${display.bus}`}
              layout="below"
              icon={<BrightnessIcon size="1.1em" />}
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
              disabled={!display.enabled}
              onChange={(val: number) =>
                brightnessStore.setDisplayBrightness(display.bus, val)
              }
            />
          </PanelSectionRow>
        ))}

        {displays
          .filter((d) => !d.ddc_supported)
          .map((display) => (
            <PanelSectionRow key={`unsupported-${display.id}`}>
              <Field
                label={display.name}
                description={display.error || strings.ddcUnsupported}
              />
            </PanelSectionRow>
          ))}

        {ddcSupportedDisplays.length > 1 &&
          ddcSupportedDisplays.map((display) => (
            <PanelSectionRow key={`toggle-${display.id}`}>
              <ToggleField
                label={display.name}
                description={`/dev/i2c-${display.bus}`}
                checked={display.enabled}
                onChange={(checked: boolean) =>
                  void brightnessStore.updateSettings({
                    enabled_displays: { [display.id]: checked },
                  })
                }
              />
            </PanelSectionRow>
          ))}

        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={refreshing}
            onClick={() => void brightnessStore.refreshDisplays()}
          >
            {refreshing ? strings.scanning : strings.rescanDisplays}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title={strings.qamIntegration}>
        <PanelSectionRow>
          <ToggleField
            label={strings.injectInQam}
            description={strings.injectInQamDesc}
            checked={settings.inject_in_qam}
            onChange={(checked: boolean) =>
              void brightnessStore.updateSettings({ inject_in_qam: checked })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <ToggleField
            label={strings.syncAllDisplays}
            description={strings.syncAllDisplaysDesc}
            checked={settings.sync_all_displays}
            onChange={(checked: boolean) =>
              void brightnessStore.updateSettings({ sync_all_displays: checked })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <ToggleField
            label={strings.hideWhenNoDisplays}
            description={strings.hideWhenNoDisplaysDesc}
            checked={settings.hide_when_no_displays}
            onChange={(checked: boolean) =>
              void brightnessStore.updateSettings({ hide_when_no_displays: checked })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <ToggleField
            label={strings.hideWhenNativeBrightness}
            description={strings.hideWhenNativeBrightnessDesc}
            checked={settings.hide_when_native_brightness}
            onChange={(checked: boolean) =>
              void brightnessStore.updateSettings({
                hide_when_native_brightness: checked,
              })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <ToggleField
            label={strings.showPercentage}
            description={strings.showPercentageDesc}
            checked={settings.show_percentage}
            onChange={(checked: boolean) =>
              void brightnessStore.updateSettings({ show_percentage: checked })
            }
          />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title={strings.ddcTuning}>
        <PanelSectionRow>
          <DropdownItem
            label={strings.stepSize}
            description={strings.stepSizeDesc}
            rgOptions={stepOptions}
            selectedOption={settings.step_size}
            onChange={(opt) =>
              void brightnessStore.updateSettings({ step_size: Number(opt.data) })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <DropdownItem
            label={strings.sleepMultiplier}
            description={strings.sleepMultiplierDesc}
            rgOptions={timingOptions}
            selectedOption={settings.sleep_multiplier}
            onChange={(opt) =>
              void brightnessStore.updateSettings({
                sleep_multiplier: Number(opt.data),
              })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <SliderField
            label={strings.minBrightness}
            value={clampSliderValue(
              settings.min_brightness,
              0,
              Math.min(50, settings.max_brightness - 10)
            )}
            min={0}
            max={Math.min(50, settings.max_brightness - 10)}
            step={5}
            showValue
            valueSuffix="%"
            onChange={(val: number) =>
              void brightnessStore.updateSettings({ min_brightness: val })
            }
          />
        </PanelSectionRow>

        <PanelSectionRow>
          <SliderField
            label={strings.maxBrightness}
            value={clampSliderValue(
              settings.max_brightness,
              Math.max(50, settings.min_brightness + 10),
              100
            )}
            min={Math.max(50, settings.min_brightness + 10)}
            max={100}
            step={5}
            showValue
            valueSuffix="%"
            onChange={(val: number) =>
              void brightnessStore.updateSettings({ max_brightness: val })
            }
          />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title={strings.updatesSection}>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={checkingUpdate || installingUpdate}
            onClick={() => void brightnessStore.checkForUpdates()}
          >
            {checkingUpdate ? strings.checkingUpdates : strings.checkForUpdates}
          </ButtonItem>
        </PanelSectionRow>

        {updateInfo && updateInfo.ok && !updateInfo.update_available && !updateInstallResult && (
          <PanelSectionRow>
            <Field
              label={strings.upToDate}
              description={`v${updateInfo.current_version}`}
              bottomSeparator="none"
            />
          </PanelSectionRow>
        )}

        {updateInfo && updateInfo.ok && updateInfo.update_available && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={installingUpdate}
              description={`${strings.updateAvailableLabel}: v${updateInfo.latest_version}`}
              onClick={() => void brightnessStore.installLatestUpdate()}
            >
              {installingUpdate
                ? strings.installingUpdate
                : `${strings.installUpdate} (v${updateInfo.latest_version})`}
            </ButtonItem>
          </PanelSectionRow>
        )}

        {updateInfo && !updateInfo.ok && updateInfo.error && (
          <PanelSectionRow>
            <Field
              label={strings.updateErrorLabel}
              description={updateInfo.error}
              bottomSeparator="none"
            />
          </PanelSectionRow>
        )}

        {updateInstallResult && updateInstallResult.ok && updateInstallResult.reload_required && (
          <PanelSectionRow>
            <Field
              label={`${strings.updateInstalledTitle} (v${updateInstallResult.installed_version})`}
              description={strings.updateInstalledDesc}
              bottomSeparator="none"
            />
          </PanelSectionRow>
        )}

        {updateInstallResult && !updateInstallResult.ok && updateInstallResult.error && (
          <PanelSectionRow>
            <Field
              label={strings.updateErrorLabel}
              description={updateInstallResult.error}
              bottomSeparator="none"
            />
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title={strings.diagnostics}>
        <PanelSectionRow>
          <Field label={strings.qamHookStatus} bottomSeparator="none">
            {patchStatusText}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label={strings.ddcutilLabel} bottomSeparator="none">
            {status?.backend_mode === "ddcutil"
              ? `ddcutil v${status.ddcutil_version || "?"}`
              : status?.backend_mode === "native_i2c"
              ? strings.nativeI2cBackend
              : strings.notInstalled}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label={strings.i2cLabel} bottomSeparator="none">
            {status ? String(status.i2c_devices_count) : "-"}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label={strings.permissionsLabel} bottomSeparator="none">
            {status ? (status.is_root ? "root" : "user") : "-"}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label={strings.versionLabel} bottomSeparator="none">
            {status?.plugin_version ?? "1.2.0"}
          </Field>
        </PanelSectionRow>
        {(status?.last_error || lastClientError) && (
          <PanelSectionRow>
            <Field
              label="Error"
              description={status?.last_error || lastClientError || ""}
              bottomSeparator="none"
            />
          </PanelSectionRow>
        )}
      </PanelSection>
    </>
  );
};
