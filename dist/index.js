const manifest = {"name":"Decky Brightness Control"};
const API_VERSION = 3;
const internalAPIConnection = window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit;
if (!internalAPIConnection) {
    throw new Error('[@decky/api]: Failed to connect to the loader as as the loader API was not initialized. This is likely a bug in Decky Loader.');
}
let api;
try {
    api = internalAPIConnection.connect(API_VERSION, manifest.name);
}
catch {
    api = internalAPIConnection.connect(1, manifest.name);
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version 1. Some features may not work.`);
}
if (api._version != API_VERSION) {
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version ${api._version}. Some features may not work.`);
}
const callable = api.callable;
const definePlugin = (fn) => {
    return (...args) => {
        return fn(...args);
    };
};

/**
 * Crisp SteamOS-style Sun / Brightness SVG icon matching native QAM slider icons.
 */
const BrightnessIcon = ({ size = "1em" }) => (SP_REACT.createElement("svg", { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2", strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": "true", style: { display: "block" } },
    SP_REACT.createElement("circle", { cx: "12", cy: "12", r: "4.5", fill: "currentColor" }),
    SP_REACT.createElement("line", { x1: "12", y1: "2", x2: "12", y2: "4.5" }),
    SP_REACT.createElement("line", { x1: "12", y1: "19.5", x2: "12", y2: "22" }),
    SP_REACT.createElement("line", { x1: "4.93", y1: "4.93", x2: "6.7", y2: "6.7" }),
    SP_REACT.createElement("line", { x1: "17.3", y1: "17.3", x2: "19.07", y2: "19.07" }),
    SP_REACT.createElement("line", { x1: "2", y1: "12", x2: "4.5", y2: "12" }),
    SP_REACT.createElement("line", { x1: "19.5", y1: "12", x2: "22", y2: "12" }),
    SP_REACT.createElement("line", { x1: "4.93", y1: "19.07", x2: "6.7", y2: "17.3" }),
    SP_REACT.createElement("line", { x1: "17.3", y1: "6.7", x2: "19.07", y2: "4.93" })));

/**
 * Defensive React ErrorBoundary ensuring any unexpected error in injected UI
 * silently degrades without ever affecting Steam's native Quick Access Menu.
 */
class ErrorBoundary extends SP_REACT.Component {
    constructor() {
        super(...arguments);
        this.state = { hasError: false };
    }
    static getDerivedStateFromError() {
        return { hasError: true };
    }
    componentDidCatch(error, info) {
        console.error("[DeckyBrightnessControl] Render error caught safely:", error, info);
    }
    render() {
        if (this.state.hasError) {
            return this.props.fallback ?? null;
        }
        return this.props.children;
    }
}

const EN = {
    brightness: "Brightness",
    externalDisplays: "External Displays (DDC/CI)",
    noDisplaysFound: "No DDC/CI displays detected",
    noDisplaysHint: "Verify that DDC/CI is enabled in your monitor or TV's on-screen menu and try rescanning.",
    ddcutilMissing: "ddcutil is not installed",
    ddcutilMissingHint: "Install the `ddcutil` package on your system to control monitor brightness over DDC/CI.",
    rescanDisplays: "Rescan Displays",
    scanning: "Scanning...",
    qamIntegration: "Quick Access Menu (QAM)",
    injectInQam: "Show above Volume & Mic",
    injectInQamDesc: "Place the brightness slider directly above the native Audio sliders in Quick Settings.",
    syncAllDisplays: "Unified slider",
    syncAllDisplaysDesc: "Control all enabled external displays together with a single slider in Quick Settings.",
    hideWhenNoDisplays: "Auto-hide if no displays",
    hideWhenNoDisplaysDesc: "Hide the Quick Settings brightness section when no DDC/CI display is connected.",
    hideWhenNativeBrightness: "Hide if native slider exists",
    hideWhenNativeBrightnessDesc: "Automatically hide DDC/CI brightness when Steam already shows a built-in brightness slider.",
    showPercentage: "Show percentage",
    showPercentageDesc: "Display the brightness percentage next to the slider.",
    ddcTuning: "DDC/CI Tuning",
    stepSize: "Slider step size",
    stepSizeDesc: "Brightness increment per gamepad D-pad press.",
    sleepMultiplier: "DDC/CI timing",
    sleepMultiplierDesc: "Increase if your TV or monitor drops commands or flickers.",
    timingFast: "Fast (0.2x)",
    timingBalanced: "Balanced (0.5x)",
    timingSafe: "Safe (1.0x)",
    timingStrict: "Strict / TVs (1.5x)",
    minBrightness: "Minimum brightness",
    maxBrightness: "Maximum brightness",
    diagnostics: "Diagnostics",
    qamHookStatus: "Quick Settings injection",
    statusActive: "Active (above Audio)",
    statusPending: "Waiting for QAM...",
    statusFallback: "Unavailable (use plugin tab)",
    versionLabel: "Version",
    ddcutilLabel: "ddcutil",
    i2cLabel: "I2C buses",
    permissionsLabel: "Backend mode",
    notInstalled: "Not installed",
    ddcUnsupported: "DDC/CI brightness unsupported",
    allDisplays: "All Displays",
};
const ES = {
    brightness: "Brillo",
    externalDisplays: "Pantallas Externas (DDC/CI)",
    noDisplaysFound: "No se detectaron pantallas DDC/CI",
    noDisplaysHint: "Verifica que DDC/CI esté activado en el menú de tu monitor o TV y vuelve a escanear.",
    ddcutilMissing: "ddcutil no está instalado",
    ddcutilMissingHint: "Instala el paquete `ddcutil` en tu sistema para controlar el brillo por DDC/CI.",
    rescanDisplays: "Volver a escanear pantallas",
    scanning: "Escaneando...",
    qamIntegration: "Menú de Acceso Rápido (QAM)",
    injectInQam: "Mostrar encima de Sonido y Mic",
    injectInQamDesc: "Coloca el deslizador de brillo justo encima de los controles de audio en Ajustes Rápidos.",
    syncAllDisplays: "Deslizador unificado",
    syncAllDisplaysDesc: "Controla todas las pantallas externas activas con un solo deslizador en Ajustes Rápidos.",
    hideWhenNoDisplays: "Ocultar si no hay pantallas",
    hideWhenNoDisplaysDesc: "Oculta la sección de brillo en Ajustes Rápidos cuando no haya pantallas DDC/CI conectadas.",
    hideWhenNativeBrightness: "Ocultar si hay brillo nativo",
    hideWhenNativeBrightnessDesc: "Oculta el control DDC/CI si Steam ya muestra un deslizador de brillo integrado.",
    showPercentage: "Mostrar porcentaje",
    showPercentageDesc: "Muestra el porcentaje de brillo junto al deslizador.",
    ddcTuning: "Ajustes de DDC/CI",
    stepSize: "Salto del deslizador",
    stepSizeDesc: "Incremento de brillo por cada pulsación del mando.",
    sleepMultiplier: "Velocidad DDC/CI",
    sleepMultiplierDesc: "Auméntalo si tu TV o monitor ignora cambios o parpadea.",
    timingFast: "Rápido (0.2x)",
    timingBalanced: "Equilibrado (0.5x)",
    timingSafe: "Seguro (1.0x)",
    timingStrict: "Estricto / TVs (1.5x)",
    minBrightness: "Brillo mínimo",
    maxBrightness: "Brillo máximo",
    diagnostics: "Diagnóstico",
    qamHookStatus: "Integración en Ajustes Rápidos",
    statusActive: "Activa (encima de Audio)",
    statusPending: "Esperando al menú QAM...",
    statusFallback: "No disponible (usa esta pestaña)",
    versionLabel: "Versión",
    ddcutilLabel: "ddcutil",
    i2cLabel: "Buses I2C",
    permissionsLabel: "Modo backend",
    notInstalled: "No instalado",
    ddcUnsupported: "Brillo DDC/CI no soportado",
    allDisplays: "Todas las pantallas",
};
const DICTIONARIES = { en: EN, es: ES };
function detectLocale() {
    try {
        const lang = (typeof navigator !== "undefined" && (navigator.language || (navigator.languages && navigator.languages[0]))) ||
            "en";
        if (lang.toLowerCase().startsWith("es")) {
            return "es";
        }
    }
    catch {
        // ignore
    }
    return "en";
}
function getStrings() {
    return DICTIONARIES[detectLocale()];
}
/**
 * Retrieve Steam's exact native localized section title for Brightness in QAM Quick Settings.
 * Falls back cleanly to locale-aware "Brillo" / "Brightness".
 */
function getNativeBrightnessSectionTitle() {
    try {
        const lm = window?.LocalizationManager;
        if (lm && typeof lm.LocalizeString === "function") {
            const localized = lm.LocalizeString("#QuickAccess_Tab_Settings_Section_Brightness_Title");
            if (typeof localized === "string" &&
                localized.trim().length > 0 &&
                !localized.startsWith("#")) {
                return localized;
            }
        }
    }
    catch {
        // ignore and use fallback
    }
    return getStrings().brightness;
}

const apiGetStatus = callable("get_status");
const apiRefreshDisplays = callable("refresh_displays");
callable("get_brightness");
const apiSetBrightness = callable("set_brightness");
const apiSetAllBrightness = callable("set_all_brightness");
const apiUpdateSettings = callable("update_settings");

const DEFAULT_SETTINGS = {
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

const THROTTLE_MS = 60;
const STALE_REFRESH_MS = 15000;
const ACTIVE_DRAG_GRACE_MS = 1200;
class BrightnessStore {
    constructor() {
        this.status = null;
        this.loading = true;
        this.refreshing = false;
        this.unmounted = false;
        this.patchState = "pending";
        this.lastClientError = null;
        this.listeners = new Set();
        this.lastRefreshMs = 0;
        this.lastUserWriteMs = 0;
        this.pendingBusTimers = new Map();
        this.pendingBusValues = new Map();
        this.pendingAllTimer = null;
        this.pendingAllValue = null;
        this.snapshot = this.buildSnapshot();
    }
    buildSnapshot() {
        return {
            status: this.status,
            loading: this.loading,
            refreshing: this.refreshing,
            unmounted: this.unmounted,
            patchState: this.patchState,
            lastClientError: this.lastClientError,
        };
    }
    emit() {
        this.snapshot = this.buildSnapshot();
        this.listeners.forEach((fn) => {
            try {
                fn();
            }
            catch (err) {
                console.warn("[DeckyBrightnessControl] Store listener error:", err);
            }
        });
    }
    getSnapshot() {
        return this.snapshot;
    }
    subscribe(listener) {
        this.listeners.add(listener);
        return () => {
            this.listeners.delete(listener);
        };
    }
    setPatchState(state) {
        if (this.patchState !== state) {
            this.patchState = state;
            this.emit();
        }
    }
    getSettings() {
        return this.status?.settings ?? DEFAULT_SETTINGS;
    }
    getActiveDisplays() {
        if (!this.status)
            return [];
        return this.status.displays.filter((d) => d.ddc_supported && d.enabled);
    }
    async init() {
        this.unmounted = false;
        this.loading = true;
        this.emit();
        try {
            const status = await apiGetStatus();
            if (this.unmounted)
                return;
            this.status = status;
            this.lastClientError = null;
            this.loading = false;
            this.lastRefreshMs = status.last_detect_ts > 0 ? status.last_detect_ts * 1000 : 0;
            this.emit();
            // If backend has not detected yet (e.g. cold startup), trigger one scan
            if (status.last_detect_ts === 0 && status.ddcutil_available) {
                void this.refreshDisplays();
            }
        }
        catch (err) {
            if (this.unmounted)
                return;
            this.loading = false;
            this.lastClientError = err instanceof Error ? err.message : String(err);
            this.emit();
        }
    }
    async refreshDisplays() {
        if (this.unmounted || this.refreshing)
            return;
        this.refreshing = true;
        this.emit();
        try {
            const status = await apiRefreshDisplays();
            if (this.unmounted)
                return;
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
        }
        catch (err) {
            if (this.unmounted)
                return;
            this.lastClientError = err instanceof Error ? err.message : String(err);
        }
        finally {
            if (!this.unmounted) {
                this.loading = false;
                this.refreshing = false;
                this.emit();
            }
        }
    }
    refreshIfStale(maxAgeMs = STALE_REFRESH_MS) {
        if (this.unmounted || this.refreshing)
            return;
        if (Date.now() - this.lastUserWriteMs < ACTIVE_DRAG_GRACE_MS)
            return;
        if (Date.now() - this.lastRefreshMs >= maxAgeMs) {
            void this.refreshDisplays();
        }
    }
    clampBrightness(value) {
        const s = this.getSettings();
        const rounded = Math.round(value);
        return Math.max(s.min_brightness, Math.min(s.max_brightness, rounded));
    }
    setDisplayBrightness(bus, value) {
        if (this.unmounted || !this.status)
            return;
        const clamped = this.clampBrightness(value);
        this.lastUserWriteMs = Date.now();
        this.status = {
            ...this.status,
            displays: this.status.displays.map((d) => d.bus === bus ? { ...d, brightness: clamped } : d),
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
    setAllDisplayBrightness(value) {
        if (this.unmounted || !this.status)
            return;
        const clamped = this.clampBrightness(value);
        this.lastUserWriteMs = Date.now();
        this.status = {
            ...this.status,
            displays: this.status.displays.map((d) => d.ddc_supported && d.enabled ? { ...d, brightness: clamped } : d),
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
    async updateSettings(patch) {
        if (this.unmounted)
            return;
        const prevSettings = this.getSettings();
        const optimistic = {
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
            if (this.unmounted)
                return;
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
        }
        catch (err) {
            console.warn("[DeckyBrightnessControl] update_settings failed:", err);
        }
    }
    dispose() {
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
const brightnessStore = new BrightnessStore();
function useBrightnessStore() {
    const [snapshot, setSnapshot] = SP_REACT.useState(() => brightnessStore.getSnapshot());
    SP_REACT.useEffect(() => {
        setSnapshot(brightnessStore.getSnapshot());
        return brightnessStore.subscribe(() => {
            setSnapshot(brightnessStore.getSnapshot());
        });
    }, []);
    return snapshot;
}

/**
 * Full configuration, display management, and diagnostics panel inside Decky's plugin list.
 * Also provides direct brightness sliders as a reliable fallback.
 */
const PluginPanel = () => {
    const { status, loading, refreshing, patchState, lastClientError } = useBrightnessStore();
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
    const patchStatusText = patchState === "patched"
        ? strings.statusActive
        : patchState === "pending"
            ? strings.statusPending
            : strings.statusFallback;
    const ddcSupportedDisplays = displays.filter((d) => d.ddc_supported);
    return (SP_REACT.createElement(SP_REACT.Fragment, null,
        SP_REACT.createElement(DFL.PanelSection, { title: strings.externalDisplays },
            status && !status.ddcutil_available && (SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.ddcutilMissing, description: strings.ddcutilMissingHint }))),
            (!status || status.ddcutil_available) && !loading && displays.length === 0 && (SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.noDisplaysFound, description: strings.noDisplaysHint }))),
            ddcSupportedDisplays.map((display) => (SP_REACT.createElement(DFL.PanelSectionRow, { key: `slider-${display.id}` },
                SP_REACT.createElement(DFL.SliderField, { label: display.name, description: `${display.drm_connector || `Bus ${display.bus}`} • /dev/i2c-${display.bus}`, layout: "below", icon: SP_REACT.createElement(BrightnessIcon, { size: "1.1em" }), value: display.brightness, min: settings.min_brightness, max: settings.max_brightness, step: settings.step_size, showValue: settings.show_percentage, valueSuffix: "%", disabled: !display.enabled, onChange: (val) => brightnessStore.setDisplayBrightness(display.bus, val) })))),
            displays
                .filter((d) => !d.ddc_supported)
                .map((display) => (SP_REACT.createElement(DFL.PanelSectionRow, { key: `unsupported-${display.id}` },
                SP_REACT.createElement(DFL.Field, { label: display.name, description: display.error || strings.ddcUnsupported })))),
            ddcSupportedDisplays.length > 1 &&
                ddcSupportedDisplays.map((display) => (SP_REACT.createElement(DFL.PanelSectionRow, { key: `toggle-${display.id}` },
                    SP_REACT.createElement(DFL.ToggleField, { label: display.name, description: `/dev/i2c-${display.bus}`, checked: display.enabled, onChange: (checked) => void brightnessStore.updateSettings({
                            enabled_displays: { [display.id]: checked },
                        }) })))),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.ButtonItem, { layout: "below", disabled: refreshing, onClick: () => void brightnessStore.refreshDisplays() }, refreshing ? strings.scanning : strings.rescanDisplays))),
        SP_REACT.createElement(DFL.PanelSection, { title: strings.qamIntegration },
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.ToggleField, { label: strings.injectInQam, description: strings.injectInQamDesc, checked: settings.inject_in_qam, onChange: (checked) => void brightnessStore.updateSettings({ inject_in_qam: checked }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.ToggleField, { label: strings.syncAllDisplays, description: strings.syncAllDisplaysDesc, checked: settings.sync_all_displays, onChange: (checked) => void brightnessStore.updateSettings({ sync_all_displays: checked }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.ToggleField, { label: strings.hideWhenNoDisplays, description: strings.hideWhenNoDisplaysDesc, checked: settings.hide_when_no_displays, onChange: (checked) => void brightnessStore.updateSettings({ hide_when_no_displays: checked }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.ToggleField, { label: strings.hideWhenNativeBrightness, description: strings.hideWhenNativeBrightnessDesc, checked: settings.hide_when_native_brightness, onChange: (checked) => void brightnessStore.updateSettings({
                        hide_when_native_brightness: checked,
                    }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.ToggleField, { label: strings.showPercentage, description: strings.showPercentageDesc, checked: settings.show_percentage, onChange: (checked) => void brightnessStore.updateSettings({ show_percentage: checked }) }))),
        SP_REACT.createElement(DFL.PanelSection, { title: strings.ddcTuning },
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.DropdownItem, { label: strings.stepSize, description: strings.stepSizeDesc, rgOptions: stepOptions, selectedOption: settings.step_size, onChange: (opt) => void brightnessStore.updateSettings({ step_size: Number(opt.data) }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.DropdownItem, { label: strings.sleepMultiplier, description: strings.sleepMultiplierDesc, rgOptions: timingOptions, selectedOption: settings.sleep_multiplier, onChange: (opt) => void brightnessStore.updateSettings({
                        sleep_multiplier: Number(opt.data),
                    }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.SliderField, { label: strings.minBrightness, value: settings.min_brightness, min: 0, max: Math.min(50, settings.max_brightness - 10), step: 5, showValue: true, valueSuffix: "%", onChange: (val) => void brightnessStore.updateSettings({ min_brightness: val }) })),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.SliderField, { label: strings.maxBrightness, value: settings.max_brightness, min: Math.max(50, settings.min_brightness + 10), max: 100, step: 5, showValue: true, valueSuffix: "%", onChange: (val) => void brightnessStore.updateSettings({ max_brightness: val }) }))),
        SP_REACT.createElement(DFL.PanelSection, { title: strings.diagnostics },
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.qamHookStatus, bottomSeparator: "none" }, patchStatusText)),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.ddcutilLabel, bottomSeparator: "none" }, status?.ddcutil_available
                    ? `v${status.ddcutil_version || "?"}`
                    : strings.notInstalled)),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.i2cLabel, bottomSeparator: "none" }, status ? String(status.i2c_devices_count) : "-")),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.permissionsLabel, bottomSeparator: "none" }, status ? (status.is_root ? "root" : "user") : "-")),
            SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: strings.versionLabel, bottomSeparator: "none" }, status?.plugin_version ?? "1.0.0")),
            (status?.last_error || lastClientError) && (SP_REACT.createElement(DFL.PanelSectionRow, null,
                SP_REACT.createElement(DFL.Field, { label: "Error", description: status?.last_error || lastClientError || "", bottomSeparator: "none" }))))));
};

/**
 * Brightness section injected directly above the native Audio (Volume & Mic)
 * sliders in Steam's Quick Access Menu Quick Settings tab.
 */
const QAMBrightnessSection = () => {
    const { status, refreshing, unmounted } = useBrightnessStore();
    const [nativeBrightnessPresent, setNativeBrightnessPresent] = SP_REACT.useState(false);
    const markerRef = SP_REACT.useRef(null);
    const settings = status?.settings ?? DEFAULT_SETTINGS;
    const strings = getStrings();
    const sectionTitle = getNativeBrightnessSectionTitle();
    // Refresh displays automatically if stale when the Quick Settings tab opens
    SP_REACT.useEffect(() => {
        if (!unmounted) {
            brightnessStore.refreshIfStale();
        }
    }, [unmounted]);
    // Optional check: detect if Steam already rendered a built-in brightness section
    SP_REACT.useEffect(() => {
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
                if (ourSection && ourSection.contains(el))
                    continue;
                if (el.childElementCount === 0 &&
                    el.textContent &&
                    el.textContent.trim().toLowerCase() === expectedTitle) {
                    foundOther = true;
                    break;
                }
            }
            setNativeBrightnessPresent(foundOther);
        }
        catch {
            setNativeBrightnessPresent(false);
        }
    }, [settings.hide_when_native_brightness, sectionTitle, status?.displays.length]);
    if (unmounted || !settings.inject_in_qam) {
        return null;
    }
    if (settings.hide_when_native_brightness && nativeBrightnessPresent) {
        return null;
    }
    const activeDisplays = (status?.displays ?? []).filter((d) => d.ddc_supported && d.enabled);
    if (activeDisplays.length === 0) {
        if (settings.hide_when_no_displays || !status) {
            return null;
        }
        return (SP_REACT.createElement("div", { "data-decky-brightness-section": "true" },
            SP_REACT.createElement("span", { ref: markerRef, style: { display: "none" } }),
            SP_REACT.createElement(DFL.PanelSection, { title: sectionTitle },
                SP_REACT.createElement(DFL.PanelSectionRow, null,
                    SP_REACT.createElement(DFL.ButtonItem, { layout: "below", bottomSeparator: "none", disabled: refreshing, onClick: () => void brightnessStore.refreshDisplays() }, refreshing ? strings.scanning : strings.rescanDisplays)))));
    }
    const useUnified = settings.sync_all_displays || activeDisplays.length === 1;
    const unifiedValue = activeDisplays.length === 1
        ? activeDisplays[0].brightness
        : Math.round(activeDisplays.reduce((acc, d) => acc + d.brightness, 0) / activeDisplays.length);
    return (SP_REACT.createElement("div", { "data-decky-brightness-section": "true" },
        SP_REACT.createElement("span", { ref: markerRef, style: { display: "none" } }),
        SP_REACT.createElement(DFL.PanelSection, { title: sectionTitle }, useUnified ? (SP_REACT.createElement(DFL.PanelSectionRow, null,
            SP_REACT.createElement(DFL.SliderField, { icon: SP_REACT.createElement(BrightnessIcon, { size: "1.25em" }), value: unifiedValue, min: settings.min_brightness, max: settings.max_brightness, step: settings.step_size, showValue: settings.show_percentage, valueSuffix: "%", bottomSeparator: "none", onChange: (val) => {
                    if (activeDisplays.length === 1) {
                        brightnessStore.setDisplayBrightness(activeDisplays[0].bus, val);
                    }
                    else {
                        brightnessStore.setAllDisplayBrightness(val);
                    }
                } }))) : (activeDisplays.map((display, idx) => (SP_REACT.createElement(DFL.PanelSectionRow, { key: display.id },
            SP_REACT.createElement(DFL.SliderField, { label: display.name, layout: "below", icon: SP_REACT.createElement(BrightnessIcon, { size: "1.15em" }), value: display.brightness, min: settings.min_brightness, max: settings.max_brightness, step: settings.step_size, showValue: settings.show_percentage, valueSuffix: "%", bottomSeparator: idx === activeDisplays.length - 1 ? "none" : "standard", onChange: (val) => brightnessStore.setDisplayBrightness(display.bus, val) }))))))));
};

/**
 * Stable module-scoped wrapper component so React NEVER unmounts or remounts
 * Steam's native Quick Settings panel across QAM re-renders.
 */
const SettingsPanelWithDDCBrightness = ({ originalPanel, }) => (SP_REACT.createElement(SP_REACT.Fragment, null,
    SP_REACT.createElement(ErrorBoundary, null,
        SP_REACT.createElement(QAMBrightnessSection, null)),
    originalPanel));
/**
 * Identify Steam's Quick Access Menu Settings tab in a language-independent
 * and enum-shift-resilient manner.
 */
function isSettingsTab(tab, settingsTabEnumValue) {
    if (!tab || typeof tab !== "object") {
        return false;
    }
    // Primary check: Steam's exact untranslated localization key on the tab title element
    const locId = tab.title?.props?.locId;
    if (locId === "#QuickAccess_Tab_Settings_Title") {
        return true;
    }
    // Secondary check: enum key match (only when locId is absent or matches Settings)
    const expectedKey = typeof DFL.QuickAccessTab?.Settings === "number"
            ? DFL.QuickAccessTab.Settings
            : 4;
    if (tab.key === expectedKey && (!locId || locId === "#QuickAccess_Tab_Settings_Title")) {
        return true;
    }
    return false;
}
/**
 * Pure helper that wraps props for Steam's QAM tab panel renderer (`sFi`)
 * without mutating the original React props object.
 */
function wrapSettingsTabProps(props, settingsTabEnumValue) {
    if (!props || typeof props !== "object") {
        return props;
    }
    const tab = props.tab;
    if (!isSettingsTab(tab) || !tab.panel) {
        return props;
    }
    // Guard against double-wrapping
    if (tab.panel?.type === SettingsPanelWithDDCBrightness) {
        return props;
    }
    return {
        ...props,
        tab: {
            ...tab,
            panel: SP_REACT.createElement(SettingsPanelWithDDCBrightness, {
                originalPanel: tab.panel,
            }),
        },
    };
}
/**
 * Extract the React Fiber node attached to a DOM element (React 17/18/19 compatible).
 */
function getFiberFromElement(element) {
    if (!element || typeof element !== "object") {
        return null;
    }
    try {
        const keys = Object.keys(element);
        for (const key of keys) {
            if (key.startsWith("__reactFiber$") || key.startsWith("__reactInternalInstance$")) {
                return element[key];
            }
        }
        for (const key of keys) {
            if (key.startsWith("__reactContainer$")) {
                const container = element[key];
                return container?.current ?? container;
            }
        }
    }
    catch {
        return null;
    }
    return null;
}
/**
 * Extract the React.memo component object from a Fiber node if it is Steam's
 * QAM Tab Panel memo wrapper (`sFi`).
 *
 * CRITICAL React 18/19 detail:
 * For `React.memo(fn)` without a custom comparator (SimpleMemoComponent, tag=15),
 * React sets `fiber.elementType = memoObject` and `fiber.type = fn` (unwrapped!).
 * For MemoComponent (tag=14), `fiber.type` and `fiber.elementType` are both `memoObject`.
 * Checking `elementType` first handles BOTH tag=14 and tag=15 reliably.
 */
function getTabPanelMemoFromFiber(fiber) {
    if (!fiber || typeof fiber !== "object")
        return null;
    const props = fiber.memoizedProps ?? fiber.pendingProps;
    if (!props || typeof props !== "object") {
        return null;
    }
    const tab = props.tab;
    if (!tab || typeof tab !== "object") {
        return null;
    }
    if (!("key" in tab) || !("panel" in tab) || !("activeTab" in props)) {
        return null;
    }
    const candidate = fiber.elementType &&
        typeof fiber.elementType === "object" &&
        typeof fiber.elementType.type === "function"
        ? fiber.elementType
        : fiber.type &&
            typeof fiber.type === "object" &&
            typeof fiber.type.type === "function"
            ? fiber.type
            : null;
    return candidate;
}
/**
 * Bounded BFS over a React Fiber tree to find Steam's QAM Tab Panel React.memo
 * object AND all currently mounted fibers sharing that memo component.
 */
function findTabPanelMemoInFiber(rootFiber, maxNodes = 8000) {
    if (!rootFiber)
        return null;
    // Walk upward briefly in case we started from an inner DOM element like #QuickAccess-Menu
    let topNode = rootFiber;
    let stepsUp = 0;
    while (topNode.return && stepsUp < 16) {
        topNode = topNode.return;
        stepsUp++;
    }
    const visited = new Set();
    const queue = [topNode];
    if (rootFiber !== topNode) {
        queue.push(rootFiber);
    }
    let foundMemo = null;
    const matchingFibers = [];
    let scanned = 0;
    while (queue.length > 0 && scanned < maxNodes) {
        const node = queue.shift();
        if (!node || visited.has(node))
            continue;
        visited.add(node);
        scanned++;
        const memo = getTabPanelMemoFromFiber(node);
        if (memo) {
            if (!foundMemo) {
                foundMemo = memo;
            }
            if (memo === foundMemo) {
                matchingFibers.push(node);
            }
        }
        if (node.child && !visited.has(node.child)) {
            queue.push(node.child);
        }
        if (node.sibling && !visited.has(node.sibling)) {
            queue.push(node.sibling);
        }
    }
    if (!foundMemo) {
        return null;
    }
    return { memoComponent: foundMemo, fibers: matchingFibers };
}
/**
 * Patch a discovered React.memo QAM Tab Panel component AND synchronize
 * `fiber.type` / `fiber.alternate.type` on already-mounted SimpleMemoComponent
 * fibers so the patch takes effect immediately on the very next render.
 */
function applyTabPanelMemoPatch(discovered, patchFn = DFL.beforePatch) {
    const { memoComponent, fibers } = discovered;
    const originalFn = memoComponent.type;
    let disposed = false;
    const activePatch = patchFn(memoComponent, "type", (args) => {
        try {
            if (disposed || !Array.isArray(args) || args.length === 0) {
                return;
            }
            const nextProps = wrapSettingsTabProps(args[0]);
            if (nextProps !== args[0]) {
                args[0] = nextProps;
            }
        }
        catch (err) {
            console.warn("[DeckyBrightnessControl] QAM patch handler error:", err);
        }
    });
    const patchedFn = memoComponent.type;
    const updatedFibers = [];
    // Synchronize existing SimpleMemoComponent (tag=15) fibers & their double-buffer alternates
    for (const fiber of fibers) {
        for (const target of [fiber, fiber?.alternate]) {
            if (target && target.type === originalFn) {
                target.type = patchedFn;
                updatedFibers.push(target);
            }
        }
    }
    return {
        unpatch: () => {
            if (disposed)
                return;
            disposed = true;
            for (const target of updatedFibers) {
                try {
                    if (target && target.type === patchedFn) {
                        target.type = originalFn;
                    }
                }
                catch {
                    // ignore
                }
            }
            updatedFibers.length = 0;
            try {
                activePatch.unpatch();
            }
            catch (err) {
                console.warn("[DeckyBrightnessControl] Error while unpatching QAM:", err);
            }
        },
    };
}
function collectCandidateDocuments() {
    const docs = new Set();
    try {
        const sp = DFL.findSP?.();
        if (sp?.document) {
            docs.add(sp.document);
        }
    }
    catch {
        // ignore
    }
    try {
        const winStore = DFL.Router?.WindowStore ?? window?.SteamUIStore?.WindowStore;
        const windows = winStore?.SteamUIWindows;
        if (Array.isArray(windows)) {
            for (const w of windows) {
                const doc = w?.BrowserWindow?.document ?? w?.m_popup?.document ?? w?.document;
                if (doc)
                    docs.add(doc);
            }
        }
        const mainDoc = winStore?.GamepadUIMainWindowInstance?.BrowserWindow?.document;
        if (mainDoc)
            docs.add(mainDoc);
    }
    catch {
        // ignore
    }
    try {
        if (typeof document !== "undefined" && document) {
            docs.add(document);
        }
    }
    catch {
        // ignore
    }
    return Array.from(docs);
}
function discoverQAMTabPanelMemo() {
    // Strategy 1: Steam Gamepad Navigation Tree -> QuickAccess-NA root element
    try {
        const trees = DFL.getGamepadNavigationTrees?.();
        if (Array.isArray(trees)) {
            const qamTree = trees.find((t) => t?.m_ID === "QuickAccess-NA");
            const el = qamTree?.Root?.Element;
            if (el) {
                const fiber = getFiberFromElement(el);
                const found = findTabPanelMemoInFiber(fiber);
                if (found)
                    return found;
            }
        }
    }
    catch {
        // ignore and try Strategy 2
    }
    // Strategy 2 & 3: Search Steam UI documents for #QuickAccess-Menu, #MainNavMenu-Rest, #root
    const docs = collectCandidateDocuments();
    const selectors = ["QuickAccess-Menu", "MainNavMenu-Rest", "root"];
    for (const doc of docs) {
        for (const id of selectors) {
            try {
                const el = doc.getElementById(id);
                if (!el)
                    continue;
                const fiber = getFiberFromElement(el);
                const found = findTabPanelMemoInFiber(fiber);
                if (found)
                    return found;
            }
            catch {
                // continue
            }
        }
    }
    return null;
}
/**
 * Install the native Quick Access Menu Quick Settings patch with resilient retry
 * on Steam startup and clean teardown on plugin unload.
 */
function installQAMQuickSettingsPatch() {
    let disposed = false;
    let activeHandle = null;
    let retryTimer = null;
    let attempts = 0;
    const MAX_ATTEMPTS = 60;
    const tryInstall = () => {
        if (disposed || activeHandle)
            return;
        attempts++;
        try {
            const discovered = discoverQAMTabPanelMemo();
            if (discovered && typeof discovered.memoComponent.type === "function") {
                activeHandle = applyTabPanelMemoPatch(discovered);
                brightnessStore.setPatchState("patched");
                console.info(`[DeckyBrightnessControl] Patched QAM Quick Settings tab panel on attempt ${attempts} (${discovered.fibers.length} mounted tab fiber(s))`);
                return;
            }
        }
        catch (err) {
            console.warn("[DeckyBrightnessControl] QAM discovery error:", err);
        }
        if (attempts < MAX_ATTEMPTS && !disposed) {
            const delayMs = attempts < 20 ? 500 : 2500;
            retryTimer = setTimeout(tryInstall, delayMs);
        }
        else if (!disposed) {
            brightnessStore.setPatchState("fallback");
            console.warn("[DeckyBrightnessControl] Could not locate QAM Quick Settings tab panel; plugin tab remains available.");
        }
    };
    tryInstall();
    return {
        unpatch: () => {
            disposed = true;
            if (retryTimer !== null) {
                clearTimeout(retryTimer);
                retryTimer = null;
            }
            if (activeHandle) {
                activeHandle.unpatch();
                activeHandle = null;
            }
        },
    };
}

var index = definePlugin(() => {
    void brightnessStore.init();
    const qamPatch = installQAMQuickSettingsPatch();
    return {
        name: "Decky Brightness Control",
        titleView: (SP_REACT.createElement("div", { className: DFL.staticClasses.Title }, "Decky Brightness Control")),
        content: (SP_REACT.createElement(ErrorBoundary, null,
            SP_REACT.createElement(PluginPanel, null))),
        icon: SP_REACT.createElement(BrightnessIcon, { size: "1.2em" }),
        onDismantle() {
            qamPatch.unpatch();
            brightnessStore.dispose();
        },
    };
});

export { index as default };
//# sourceMappingURL=index.js.map
