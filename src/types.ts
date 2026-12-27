export interface DisplayInfo {
  id: string;
  display_number: number;
  bus: number;
  name: string;
  manufacturer: string;
  model: string;
  serial: string;
  drm_connector: string;
  brightness: number;
  raw_value: number;
  max_value: number;
  ddc_supported: boolean;
  enabled: boolean;
  error: string | null;
}

export interface PluginSettings {
  inject_in_qam: boolean;
  sync_all_displays: boolean;
  hide_when_no_displays: boolean;
  hide_when_native_brightness: boolean;
  step_size: number;
  sleep_multiplier: number;
  min_brightness: number;
  max_brightness: number;
  show_percentage: boolean;
  enabled_displays: Record<string, boolean>;
}

export type BackendMode = "ddcutil" | "native_i2c" | "none";

export interface PluginStatus {
  plugin_version: string;
  backend_mode: BackendMode;
  ddcutil_available: boolean;
  ddcutil_path: string | null;
  ddcutil_version: string | null;
  i2c_devices_count: number;
  is_root: boolean;
  displays: DisplayInfo[];
  settings: PluginSettings;
  last_detect_ts: number;
  last_error: string | null;
}

export interface UpdateCheckResult {
  ok: boolean;
  current_version: string;
  latest_version: string | null;
  tag_name: string | null;
  release_name: string | null;
  release_url: string;
  download_url: string | null;
  asset_name: string | null;
  asset_size: number;
  update_available: boolean;
  error: string | null;
}

export interface UpdateInstallResult {
  ok: boolean;
  installed_version: string | null;
  files_updated: number;
  reload_required: boolean;
  already_up_to_date?: boolean;
  error: string | null;
}

export type PatchState = "pending" | "patched" | "fallback";

export interface StoreSnapshot {
  status: PluginStatus | null;
  loading: boolean;
  refreshing: boolean;
  unmounted: boolean;
  patchState: PatchState;
  lastClientError: string | null;
  updateInfo: UpdateCheckResult | null;
  checkingUpdate: boolean;
  installingUpdate: boolean;
  updateInstallResult: UpdateInstallResult | null;
}

export const DEFAULT_SETTINGS: PluginSettings = {
  inject_in_qam: true,
  sync_all_displays: true,
  hide_when_no_displays: true,
  hide_when_native_brightness: false,
  step_size: 5,
  sleep_multiplier: 0.5,
  min_brightness: 0,
  max_brightness: 100,
  show_percentage: true,
  enabled_displays: {},
};
