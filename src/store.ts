import React from "react";
import {
  apiCheckForUpdates,
  apiGetStatus,
  apiInstallLatestUpdate,
  apiRefreshDisplays,
  apiSetAllBrightness,
  apiSetBrightness,
  apiUpdateSettings,
} from "./api";
import {
  DEFAULT_SETTINGS,
  DisplayInfo,
  PatchState,
  PluginSettings,
  PluginStatus,
  StoreSnapshot,
  UpdateCheckResult,
  UpdateInstallResult,
} from "./types";

type Listener = () => void;

const THROTTLE_MS = 60;
const STALE_REFRESH_MS = 15000;
const ACTIVE_DRAG_GRACE_MS = 1200;

export function clampSliderValue(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, Math.round(value)));
}

export class BrightnessStore {
  private status: PluginStatus | null = null;
  private loading = true;
  private refreshing = false;
  private unmounted = false;
  private patchState: PatchState = "pending";
  private lastClientError: string | null = null;

  private updateInfo: UpdateCheckResult | null = null;
  private checkingUpdate = false;
  private installingUpdate = false;
  private updateInstallResult: UpdateInstallResult | null = null;

  private listeners = new Set<Listener>();
  private snapshot: StoreSnapshot;

  private lastRefreshMs = 0;
  private lastUserWriteMs = 0;
  private pendingBusTimers = new Map<number, ReturnType<typeof setTimeout>>();
  private pendingBusValues = new Map<number, number>();
  private pendingAllTimer: ReturnType<typeof setTimeout> | null = null;
  private pendingAllValue: number | null = null;

  constructor() {
    this.snapshot = this.buildSnapshot();
  }

  private buildSnapshot(): StoreSnapshot {
    return {
      status: this.status,
      loading: this.loading,
      refreshing: this.refreshing,
      unmounted: this.unmounted,
      patchState: this.patchState,
      lastClientError: this.lastClientError,
      updateInfo: this.updateInfo,
      checkingUpdate: this.checkingUpdate,
      installingUpdate: this.installingUpdate,
      updateInstallResult: this.updateInstallResult,
    };
  }

  private emit(): void {
    this.snapshot = this.buildSnapshot();
    this.listeners.forEach((fn) => {
      try {
        fn();
      } catch (err) {
        console.warn("[DeckyBrightnessControl] Store listener error:", err);
      }
    });
  }

  public getSnapshot(): StoreSnapshot {
    return this.snapshot;
  }

  public subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  public setPatchState(state: PatchState): void {
    if (this.patchState !== state) {
      this.patchState = state;
      this.emit();
    }
  }

  public getSettings(): PluginSettings {
    return this.status?.settings ?? DEFAULT_SETTINGS;
  }

  public getActiveDisplays(): DisplayInfo[] {
    if (!this.status) return [];
    return this.status.displays.filter((d) => d.ddc_supported && d.enabled);
  }

  public async init(): Promise<void> {
    this.unmounted = false;
    this.loading = true;
    this.emit();
    try {
      const status = await apiGetStatus();
      if (this.unmounted) return;
      this.status = status;
      this.lastClientError = null;
      this.loading = false;
      this.lastRefreshMs = status.last_detect_ts > 0 ? status.last_detect_ts * 1000 : 0;
      this.emit();

      if (status.last_detect_ts === 0 && status.backend_mode !== "none") {
        void this.refreshDisplays();
      }
    } catch (err) {
      if (this.unmounted) return;
      this.loading = false;
      this.lastClientError = err instanceof Error ? err.message : String(err);
      this.emit();
    }
  }

  public async refreshDisplays(): Promise<void> {
    if (this.unmounted || this.refreshing) return;
    this.refreshing = true;
    this.emit();
    try {
      const status = await apiRefreshDisplays();
      if (this.unmounted) return;
      if (Date.now() - this.lastUserWriteMs < ACTIVE_DRAG_GRACE_MS && this.status) {
        const currentByBus = new Map(this.status.displays.map((d) => [d.bus, d.brightness]));
        status.displays = status.displays.map((d) => {
          const override = currentByBus.get(d.bus);
          return override !== undefined ? { ...d, brightness: override } : d;
        });
      }
      this.status = status;
      this.lastClientError = null;
      this.lastRefreshMs = Date.now();
    } catch (err) {
      if (this.unmounted) return;
      this.lastClientError = err instanceof Error ? err.message : String(err);
    } finally {
      if (!this.unmounted) {
        this.loading = false;
        this.refreshing = false;
        this.emit();
      }
    }
  }

  public refreshIfStale(maxAgeMs: number = STALE_REFRESH_MS): void {
    if (this.unmounted || this.refreshing) return;
    if (Date.now() - this.lastUserWriteMs < ACTIVE_DRAG_GRACE_MS) return;
    if (Date.now() - this.lastRefreshMs >= maxAgeMs) {
      void this.refreshDisplays();
    }
  }

  private clampBrightness(value: number): number {
    const s = this.getSettings();
    return clampSliderValue(value, s.min_brightness, s.max_brightness);
  }

  public setDisplayBrightness(bus: number, value: number): void {
    if (this.unmounted || !this.status) return;
    const clamped = this.clampBrightness(value);
    this.lastUserWriteMs = Date.now();

    this.status = {
      ...this.status,
      displays: this.status.displays.map((d) =>
        d.bus === bus ? { ...d, brightness: clamped } : d
      ),
    };
    this.emit();

    this.pendingBusValues.set(bus, clamped);
    if (!this.pendingBusTimers.has(bus)) {
      const timer = setTimeout(() => {
        this.pendingBusTimers.delete(bus);
        const latest = this.pendingBusValues.get(bus);
        this.pendingBusValues.delete(bus);
        if (latest !== undefined && !this.unmounted) {
          void apiSetBrightness(bus, latest).catch((err) => {
            console.warn("[DeckyBrightnessControl] set_brightness failed:", err);
          });
        }
      }, THROTTLE_MS);
      this.pendingBusTimers.set(bus, timer);
    }
  }

  public setAllDisplayBrightness(value: number): void {
    if (this.unmounted || !this.status) return;
    const clamped = this.clampBrightness(value);
    this.lastUserWriteMs = Date.now();

    this.status = {
      ...this.status,
      displays: this.status.displays.map((d) =>
        d.ddc_supported && d.enabled ? { ...d, brightness: clamped } : d
      ),
    };
    this.emit();

    this.pendingAllValue = clamped;
    if (this.pendingAllTimer === null) {
      this.pendingAllTimer = setTimeout(() => {
        this.pendingAllTimer = null;
        const latest = this.pendingAllValue;
        this.pendingAllValue = null;
        if (latest !== null && !this.unmounted) {
          void apiSetAllBrightness(latest).catch((err) => {
            console.warn("[DeckyBrightnessControl] set_all_brightness failed:", err);
          });
        }
      }, THROTTLE_MS);
    }
  }

  public async updateSettings(patch: Partial<PluginSettings>): Promise<void> {
    if (this.unmounted) return;
    const prevSettings = this.getSettings();
    const optimistic: PluginSettings = {
      ...prevSettings,
      ...patch,
      enabled_displays: patch.enabled_displays
        ? { ...prevSettings.enabled_displays, ...patch.enabled_displays }
        : prevSettings.enabled_displays,
    };

    if (this.status) {
      this.status = {
        ...this.status,
        settings: optimistic,
        displays: this.status.displays.map((d) => ({
          ...d,
          enabled: optimistic.enabled_displays[d.id] ?? true,
        })),
      };
      this.emit();
    }

    try {
      const res = await apiUpdateSettings(patch);
      if (this.unmounted) return;
      if (res && res.settings && this.status) {
        this.status = {
          ...this.status,
          settings: res.settings,
          displays: this.status.displays.map((d) => ({
            ...d,
            enabled: res.settings.enabled_displays[d.id] ?? true,
          })),
        };
        this.emit();
      }
    } catch (err) {
      console.warn("[DeckyBrightnessControl] update_settings failed:", err);
    }
  }

  public async checkForUpdates(): Promise<void> {
    if (this.unmounted || this.checkingUpdate || this.installingUpdate) return;
    this.checkingUpdate = true;
    this.updateInstallResult = null;
    this.emit();
    try {
      const res = await apiCheckForUpdates();
      if (this.unmounted) return;
      this.updateInfo = res;
    } catch (err) {
      if (this.unmounted) return;
      this.updateInfo = {
        ok: false,
        current_version: this.status?.plugin_version ?? "1.2.0",
        latest_version: null,
        tag_name: null,
        release_name: null,
        release_url: "https://github.com/Cyangata/Decky-Brightness-Control/releases",
        download_url: null,
        asset_name: null,
        asset_size: 0,
        update_available: false,
        error: err instanceof Error ? err.message : String(err),
      };
    } finally {
      if (!this.unmounted) {
        this.checkingUpdate = false;
        this.emit();
      }
    }
  }

  public async installLatestUpdate(): Promise<void> {
    if (this.unmounted || this.installingUpdate) return;
    this.installingUpdate = true;
    this.updateInstallResult = null;
    this.emit();
    try {
      const res = await apiInstallLatestUpdate();
      if (this.unmounted) return;
      this.updateInstallResult = res;
      if (res.ok && res.installed_version && this.updateInfo) {
        this.updateInfo = { ...this.updateInfo, update_available: false };
      }
    } catch (err) {
      if (this.unmounted) return;
      this.updateInstallResult = {
        ok: false,
        installed_version: null,
        files_updated: 0,
        reload_required: false,
        error: err instanceof Error ? err.message : String(err),
      };
    } finally {
      if (!this.unmounted) {
        this.installingUpdate = false;
        this.emit();
      }
    }
  }

  public dispose(): void {
    this.unmounted = true;
    this.pendingBusTimers.forEach((t) => clearTimeout(t));
    this.pendingBusTimers.clear();
    this.pendingBusValues.clear();
    if (this.pendingAllTimer !== null) {
      clearTimeout(this.pendingAllTimer);
      this.pendingAllTimer = null;
    }
    this.pendingAllValue = null;
    this.emit();
  }
}

export const brightnessStore = new BrightnessStore();

export function useBrightnessStore(): StoreSnapshot {
  const [snapshot, setSnapshot] = React.useState<StoreSnapshot>(() =>
    brightnessStore.getSnapshot()
  );

  React.useEffect(() => {
    setSnapshot(brightnessStore.getSnapshot());
    return brightnessStore.subscribe(() => {
      setSnapshot(brightnessStore.getSnapshot());
    });
  }, []);

  return snapshot;
}
