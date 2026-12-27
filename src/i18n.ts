type LocaleKey = "en" | "es";

interface Strings {
  brightness: string;
  externalDisplays: string;
  noDisplaysFound: string;
  noDisplaysHint: string;
  ddcutilMissing: string;
  ddcutilMissingHint: string;
  rescanDisplays: string;
  scanning: string;
  qamIntegration: string;
  injectInQam: string;
  injectInQamDesc: string;
  syncAllDisplays: string;
  syncAllDisplaysDesc: string;
  hideWhenNoDisplays: string;
  hideWhenNoDisplaysDesc: string;
  hideWhenNativeBrightness: string;
  hideWhenNativeBrightnessDesc: string;
  showPercentage: string;
  showPercentageDesc: string;
  ddcTuning: string;
  stepSize: string;
  stepSizeDesc: string;
  sleepMultiplier: string;
  sleepMultiplierDesc: string;
  timingFast: string;
  timingBalanced: string;
  timingSafe: string;
  timingStrict: string;
  minBrightness: string;
  maxBrightness: string;
  diagnostics: string;
  qamHookStatus: string;
  statusActive: string;
  statusPending: string;
  statusFallback: string;
  versionLabel: string;
  ddcutilLabel: string;
  nativeI2cBackend: string;
  i2cLabel: string;
  permissionsLabel: string;
  notInstalled: string;
  ddcUnsupported: string;
  allDisplays: string;
  updatesSection: string;
  checkForUpdates: string;
  checkingUpdates: string;
  installUpdate: string;
  installingUpdate: string;
  upToDate: string;
  updateAvailableLabel: string;
  updateInstalledTitle: string;
  updateInstalledDesc: string;
  updateErrorLabel: string;
}

const EN: Strings = {
  brightness: "Brightness",
  externalDisplays: "External Displays (DDC/CI)",
  noDisplaysFound: "No DDC/CI displays detected",
  noDisplaysHint:
    "Verify that DDC/CI is enabled in your monitor or TV's on-screen menu and try rescanning.",
  ddcutilMissing: "ddcutil is not installed",
  ddcutilMissingHint:
    "Install the `ddcutil` package on your system to control monitor brightness over DDC/CI.",
  rescanDisplays: "Rescan Displays",
  scanning: "Scanning...",
  qamIntegration: "Quick Access Menu (QAM)",
  injectInQam: "Show above Volume & Mic",
  injectInQamDesc:
    "Place the brightness slider directly above the native Audio sliders in Quick Settings.",
  syncAllDisplays: "Unified slider",
  syncAllDisplaysDesc:
    "Control all enabled external displays together with a single slider in Quick Settings.",
  hideWhenNoDisplays: "Auto-hide if no displays",
  hideWhenNoDisplaysDesc:
    "Hide the Quick Settings brightness section when no DDC/CI display is connected.",
  hideWhenNativeBrightness: "Hide if native slider exists",
  hideWhenNativeBrightnessDesc:
    "Automatically hide DDC/CI brightness when Steam already shows a built-in brightness slider.",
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
  ddcutilLabel: "DDC backend",
  nativeI2cBackend: "Native I2C (built-in)",
  i2cLabel: "I2C buses",
  permissionsLabel: "Backend mode",
  notInstalled: "Not installed",
  ddcUnsupported: "DDC/CI brightness unsupported",
  allDisplays: "All Displays",
  updatesSection: "Updates (GitHub Releases)",
  checkForUpdates: "Check for Updates",
  checkingUpdates: "Checking GitHub...",
  installUpdate: "Install Update",
  installingUpdate: "Downloading & installing...",
  upToDate: "You are on the latest version",
  updateAvailableLabel: "Update available",
  updateInstalledTitle: "Update installed",
  updateInstalledDesc: "Reload the plugin in Decky Settings or restart Decky to activate the new version.",
  updateErrorLabel: "Update check failed",
};

const ES: Strings = {
  brightness: "Brillo",
  externalDisplays: "Pantallas Externas (DDC/CI)",
  noDisplaysFound: "No se detectaron pantallas DDC/CI",
  noDisplaysHint:
    "Verifica que DDC/CI esté activado en el menú de tu monitor o TV y vuelve a escanear.",
  ddcutilMissing: "ddcutil no está instalado",
  ddcutilMissingHint:
    "Instala el paquete `ddcutil` en tu sistema para controlar el brillo por DDC/CI.",
  rescanDisplays: "Volver a escanear pantallas",
  scanning: "Escaneando...",
  qamIntegration: "Menú de Acceso Rápido (QAM)",
  injectInQam: "Mostrar encima de Sonido y Mic",
  injectInQamDesc:
    "Coloca el deslizador de brillo justo encima de los controles de audio en Ajustes Rápidos.",
  syncAllDisplays: "Deslizador unificado",
  syncAllDisplaysDesc:
    "Controla todas las pantallas externas activas con un solo deslizador en Ajustes Rápidos.",
  hideWhenNoDisplays: "Ocultar si no hay pantallas",
  hideWhenNoDisplaysDesc:
    "Oculta la sección de brillo en Ajustes Rápidos cuando no haya pantallas DDC/CI conectadas.",
  hideWhenNativeBrightness: "Ocultar si hay brillo nativo",
  hideWhenNativeBrightnessDesc:
    "Oculta el control DDC/CI si Steam ya muestra un deslizador de brillo integrado.",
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
  ddcutilLabel: "Motor DDC",
  nativeI2cBackend: "I2C nativo (integrado)",
  i2cLabel: "Buses I2C",
  permissionsLabel: "Modo backend",
  notInstalled: "No instalado",
  ddcUnsupported: "Brillo DDC/CI no soportado",
  allDisplays: "Todas las pantallas",
  updatesSection: "Actualizaciones (GitHub)",
  checkForUpdates: "Buscar actualizaciones",
  checkingUpdates: "Consultando GitHub...",
  installUpdate: "Instalar actualización",
  installingUpdate: "Descargando e instalando...",
  upToDate: "Ya tienes la última versión",
  updateAvailableLabel: "Actualización disponible",
  updateInstalledTitle: "Actualización instalada",
  updateInstalledDesc: "Recarga el plugin en Ajustes de Decky o reinicia Decky para aplicar la nueva versión.",
  updateErrorLabel: "Error al actualizar",
};

const DICTIONARIES: Record<LocaleKey, Strings> = { en: EN, es: ES };

export function detectLocale(): LocaleKey {
  try {
    const lang =
      (typeof navigator !== "undefined" && (navigator.language || (navigator.languages && navigator.languages[0]))) ||
      "en";
    if (lang.toLowerCase().startsWith("es")) {
      return "es";
    }
  } catch {
    // ignore
  }
  return "en";
}

export function getStrings(): Strings {
  return DICTIONARIES[detectLocale()];
}

/**
 * Retrieve Steam's exact native localized section title for Brightness in QAM Quick Settings.
 * Falls back cleanly to locale-aware "Brillo" / "Brightness".
 */
export function getNativeBrightnessSectionTitle(): string {
  try {
    const lm = (window as any)?.LocalizationManager;
    if (lm && typeof lm.LocalizeString === "function") {
      const localized = lm.LocalizeString("#QuickAccess_Tab_Settings_Section_Brightness_Title");
      if (
        typeof localized === "string" &&
        localized.trim().length > 0 &&
        !localized.startsWith("#")
      ) {
        return localized;
      }
    }
  } catch {
    // ignore and use fallback
  }
  return getStrings().brightness;
}
