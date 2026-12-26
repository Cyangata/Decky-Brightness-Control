import React from "react";
import {
  apiGetStatus,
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
} from "./types";

type Listener = () => void;

const THROTTLE_MS = 60;
const STALE_REFRESH_MS = 15000;
const ACTIVE_DRAG_GRACE_MS = 1200;

export class BrightnessStore {
  private status: PluginStatus | null = null;
  private loading = true;
  private refreshing = false;
  private unmounted = false;
  private patchState: PatchState = "pending";
  private lastClientError: string | null = null;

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

      // If backend has not detected yet (e.g. cold startup), trigger one scan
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
      // If user actively dragged a slider during scan, keep their latest optimistic values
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
    const rounded = Math.round(value);
    return Math.max(s.min_brightness, Math.min(s.max_brightness, rounded));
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
