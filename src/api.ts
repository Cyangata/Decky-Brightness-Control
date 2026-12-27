import { callable } from "@decky/api";
import {
  PluginSettings,
  PluginStatus,
  UpdateCheckResult,
  UpdateInstallResult,
} from "./types";

export const apiGetStatus = callable<[], PluginStatus>("get_status");
export const apiRefreshDisplays = callable<[], PluginStatus>("refresh_displays");
export const apiGetBrightness = callable<
  [bus: number],
  { ok: boolean; bus?: number; brightness?: number; raw_value?: number; max_value?: number; error?: string }
>("get_brightness");
export const apiSetBrightness = callable<
  [bus: number, brightness: number],
  { ok: boolean; bus?: number; brightness?: number; error?: string }
>("set_brightness");
export const apiSetAllBrightness = callable<
  [brightness: number],
  { ok: boolean; updated?: Array<{ bus: number; brightness: number }>; error?: string }
>("set_all_brightness");
export const apiUpdateSettings = callable<
  [patch: Partial<PluginSettings>],
  { ok: boolean; settings: PluginSettings; error?: string }
>("update_settings");
export const apiCheckForUpdates = callable<[], UpdateCheckResult>("check_for_updates");
export const apiInstallLatestUpdate = callable<[], UpdateInstallResult>("install_latest_update");
