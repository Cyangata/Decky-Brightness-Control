import React from "react";
import {
  QuickAccessTab,
  Router,
  beforePatch,
  findSP,
  getGamepadNavigationTrees,
} from "@decky/ui";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { QAMBrightnessSection } from "../components/QAMBrightnessSection";
import { brightnessStore } from "../store";

export interface PatchHandle {
  unpatch: () => void;
}

export interface DiscoveredTabPanelMemo {
  memoComponent: { type: (...args: any[]) => any; compare?: any };
  fibers: any[];
}

interface SettingsPanelWrapperProps {
  originalPanel: React.ReactNode;
}

/**
 * Stable module-scoped wrapper component so React NEVER unmounts or remounts
 * Steam's native Quick Settings panel across QAM re-renders.
 */
export const SettingsPanelWithDDCBrightness: React.FC<SettingsPanelWrapperProps> = ({
  originalPanel,
}) => (
  <>
    <ErrorBoundary>
      <QAMBrightnessSection />
    </ErrorBoundary>
    {originalPanel}
  </>
);

/**
 * Identify Steam's Quick Access Menu Settings tab in a language-independent
 * and enum-shift-resilient manner.
 */
export function isSettingsTab(tab: any, settingsTabEnumValue?: number): boolean {
  if (!tab || typeof tab !== "object") {
    return false;
  }

  // Primary check: Steam's exact untranslated localization key on the tab title element
  const locId = tab.title?.props?.locId;
  if (locId === "#QuickAccess_Tab_Settings_Title") {
    return true;
  }

  // Secondary check: enum key match (only when locId is absent or matches Settings)
  const expectedKey =
    typeof settingsTabEnumValue === "number"
      ? settingsTabEnumValue
      : typeof QuickAccessTab?.Settings === "number"
      ? QuickAccessTab.Settings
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
export function wrapSettingsTabProps(
  props: any,
  settingsTabEnumValue?: number
): any {
  if (!props || typeof props !== "object") {
    return props;
  }
  const tab = props.tab;
  if (!isSettingsTab(tab, settingsTabEnumValue) || !tab.panel) {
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
      panel: React.createElement(SettingsPanelWithDDCBrightness, {
        originalPanel: tab.panel,
      }),
    },
  };
}

/**
 * Extract the React Fiber node attached to a DOM element (React 17/18/19 compatible).
 */
export function getFiberFromElement(element: any): any | null {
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
  } catch {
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
export function getTabPanelMemoFromFiber(
  fiber: any
): { type: (...args: any[]) => any; compare?: any } | null {
  if (!fiber || typeof fiber !== "object") return null;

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

  const candidate =
    fiber.elementType &&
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
export function findTabPanelMemoInFiber(
  rootFiber: any,
  maxNodes: number = 8000
): DiscoveredTabPanelMemo | null {
  if (!rootFiber) return null;

  // Walk upward briefly in case we started from an inner DOM element like #QuickAccess-Menu
  let topNode = rootFiber;
  let stepsUp = 0;
  while (topNode.return && stepsUp < 16) {
    topNode = topNode.return;
    stepsUp++;
  }

  const visited = new Set<any>();
  const queue: any[] = [topNode];
  if (rootFiber !== topNode) {
    queue.push(rootFiber);
  }

  let foundMemo: { type: (...args: any[]) => any; compare?: any } | null = null;
  const matchingFibers: any[] = [];
  let scanned = 0;

  while (queue.length > 0 && scanned < maxNodes) {
    const node = queue.shift();
    if (!node || visited.has(node)) continue;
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
export function applyTabPanelMemoPatch(
  discovered: DiscoveredTabPanelMemo,
  patchFn: typeof beforePatch = beforePatch
): PatchHandle {
  const { memoComponent, fibers } = discovered;
  const originalFn = memoComponent.type;
  let disposed = false;

  const activePatch = patchFn(memoComponent, "type", (args: any[]) => {
    try {
      if (disposed || !Array.isArray(args) || args.length === 0) {
        return;
      }
      const nextProps = wrapSettingsTabProps(args[0]);
      if (nextProps !== args[0]) {
        args[0] = nextProps;
      }
    } catch (err) {
      console.warn("[DeckyBrightnessControl] QAM patch handler error:", err);
    }
  });

  const patchedFn = memoComponent.type;
  const updatedFibers: any[] = [];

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
      if (disposed) return;
      disposed = true;
      for (const target of updatedFibers) {
        try {
          if (target && target.type === patchedFn) {
            target.type = originalFn;
          }
        } catch {
          // ignore
        }
      }
      updatedFibers.length = 0;
      try {
        activePatch.unpatch();
      } catch (err) {
        console.warn("[DeckyBrightnessControl] Error while unpatching QAM:", err);
      }
    },
  };
}

function collectCandidateDocuments(): Document[] {
  const docs = new Set<Document>();

  try {
    const sp = findSP?.();
    if (sp?.document) {
      docs.add(sp.document);
    }
  } catch {
    // ignore
  }

  try {
    const winStore =
      (Router as any)?.WindowStore ?? (window as any)?.SteamUIStore?.WindowStore;
    const windows = winStore?.SteamUIWindows;
    if (Array.isArray(windows)) {
      for (const w of windows) {
        const doc = w?.BrowserWindow?.document ?? w?.m_popup?.document ?? w?.document;
        if (doc) docs.add(doc);
      }
    }
    const mainDoc = winStore?.GamepadUIMainWindowInstance?.BrowserWindow?.document;
    if (mainDoc) docs.add(mainDoc);
  } catch {
    // ignore
  }

  try {
    if (typeof document !== "undefined" && document) {
      docs.add(document);
    }
  } catch {
    // ignore
  }

  return Array.from(docs);
}

function discoverQAMTabPanelMemo(): DiscoveredTabPanelMemo | null {
  let memoComponent: { type: (...args: any[]) => any; compare?: any } | null = null;
  const fiberSet = new Set<any>();

  const mergeResult = (found: DiscoveredTabPanelMemo | null): void => {
    if (!found) return;
    if (!memoComponent) {
      memoComponent = found.memoComponent;
    }
    if (found.memoComponent === memoComponent) {
      for (const f of found.fibers) {
        fiberSet.add(f);
      }
    }
  };

  // Strategy 1: Steam Gamepad Navigation Tree -> QuickAccess-NA root element
  try {
    const trees = getGamepadNavigationTrees?.();
    if (Array.isArray(trees)) {
      const qamTree = trees.find((t: any) => t?.m_ID === "QuickAccess-NA");
      const el = qamTree?.Root?.Element;
      if (el) {
        mergeResult(findTabPanelMemoInFiber(getFiberFromElement(el)));
      }
    }
  } catch {
    // ignore and try Strategy 2
  }

  // Strategy 2 & 3: Search all Steam UI documents (Embedded + BrowserView QAM)
  const docs = collectCandidateDocuments();
  const selectors = ["QuickAccess-Menu", "MainNavMenu-Rest", "root"];
  for (const doc of docs) {
    for (const id of selectors) {
      try {
        const el = doc.getElementById(id);
        if (!el) continue;
        mergeResult(findTabPanelMemoInFiber(getFiberFromElement(el)));
      } catch {
        // continue
      }
    }
  }

  if (!memoComponent) {
    return null;
  }
  return { memoComponent, fibers: Array.from(fiberSet) };
}

/**
 * Install the native Quick Access Menu Quick Settings patch with resilient retry
 * on Steam startup and clean teardown on plugin unload.
 */
export function installQAMQuickSettingsPatch(): PatchHandle {
  let disposed = false;
  let activeHandle: PatchHandle | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let attempts = 0;

  const MAX_ATTEMPTS = 60;

  const tryInstall = (): void => {
    if (disposed || activeHandle) return;
    attempts++;

    try {
      const discovered = discoverQAMTabPanelMemo();
      if (discovered && typeof discovered.memoComponent.type === "function") {
        activeHandle = applyTabPanelMemoPatch(discovered);
        brightnessStore.setPatchState("patched");
        console.info(
          `[DeckyBrightnessControl] Patched QAM Quick Settings tab panel on attempt ${attempts} (${discovered.fibers.length} mounted tab fiber(s))`
        );
        return;
      }
    } catch (err) {
      console.warn("[DeckyBrightnessControl] QAM discovery error:", err);
    }

    if (attempts < MAX_ATTEMPTS && !disposed) {
      const delayMs = attempts < 20 ? 500 : 2500;
      retryTimer = setTimeout(tryInstall, delayMs);
    } else if (!disposed) {
      brightnessStore.setPatchState("fallback");
      console.warn(
        "[DeckyBrightnessControl] Could not locate QAM Quick Settings tab panel; plugin tab remains available."
      );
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
