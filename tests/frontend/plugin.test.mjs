import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "../..");
const DIST_BUNDLE = path.join(ROOT, "dist", "index.js");

// Import real @decky/ui patcher so we test against exact Decky runtime beforePatch/unpatch!
const { beforePatch } = await import(
  path.join(ROOT, "node_modules/@decky/ui/dist/utils/patcher.js")
);

function createMockSteamEnvironment({ backendCalls = [], initialDisplays = null, mountQamImmediately = true } = {}) {
  const displays = initialDisplays ?? [
    {
      id: "GSM:LG HDR 4K:104NTMXEZ739",
      display_number: 1,
      bus: 8,
      name: "LG HDR 4K",
      manufacturer: "GSM",
      model: "LG HDR 4K",
      serial: "104NTMXEZ739",
      drm_connector: "HDMI-A-3",
      brightness: 45,
      raw_value: 45,
      max_value: 100,
      ddc_supported: true,
      enabled: true,
      error: null,
    },
  ];

  const settings = {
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

  // Minimal React stub matching SP_REACT surface used by the bundle
  const Fragment = Symbol("react.fragment");
  const createElement = (type, props, ...children) => ({
    $$typeof: Symbol.for("react.element"),
    type,
    props: {
      ...(props || {}),
      ...(children.length === 1 ? { children: children[0] } : children.length > 1 ? { children } : {}),
    },
  });

  class Component {
    constructor(props) {
      this.props = props;
      this.state = {};
    }
    setState(partial) {
      this.state = { ...this.state, ...(typeof partial === "function" ? partial(this.state) : partial) };
    }
  }

  const SP_REACT = {
    Fragment,
    Component,
    createElement,
    useState: (init) => [typeof init === "function" ? init() : init, () => {}],
    useEffect: () => {},
    useRef: (v) => ({ current: v }),
  };

  // Realistic Steam QAM sFi React.memo (SimpleMemoComponent, tag=15)
  const renderedTabs = [];
  const originalSFiFn = function sFi(props) {
    renderedTabs.push(props);
    return createElement("cFi", { tab: props.tab, bActive: props.tab.key === props.activeTab && props.bMenuVisible });
  };
  const sFiMemo = {
    $$typeof: Symbol.for("react.memo"),
    type: originalSFiFn,
    compare: null,
  };

  const originalSettingsPanel = createElement("NativeQuickSettingsNNi", {});
  const settingsTabObj = Object.freeze({
    key: 4,
    title: createElement("M4", { locId: "#QuickAccess_Tab_Settings_Title" }),
    strTitle: "Ajustes rápidos",
    panel: originalSettingsPanel,
  });
  const notificationsTabObj = Object.freeze({
    key: 0,
    title: createElement("M4", { locId: "#QuickAccess_Tab_Notifications_Title" }),
    strTitle: "Notificaciones",
    panel: createElement("NativeNotificationsPanel", {}),
  });

  // React 18 SimpleMemoComponent fiber (tag=15: elementType = sFiMemo, type = originalSFiFn!)
  const settingsAlternateFiber = {
    tag: 15,
    elementType: sFiMemo,
    type: originalSFiFn,
    memoizedProps: Object.freeze({ tab: settingsTabObj, activeTab: 0, bMenuVisible: false }),
    child: null,
    sibling: null,
    return: null,
  };
  const settingsFiber = {
    tag: 15,
    elementType: sFiMemo,
    type: originalSFiFn,
    alternate: settingsAlternateFiber,
    memoizedProps: Object.freeze({ tab: settingsTabObj, activeTab: 0, bMenuVisible: false }),
    child: null,
    sibling: null,
    return: null,
  };
  const notificationsFiber = {
    tag: 15,
    elementType: sFiMemo,
    type: originalSFiFn,
    memoizedProps: Object.freeze({ tab: notificationsTabObj, activeTab: 0, bMenuVisible: false }),
    child: null,
    sibling: settingsFiber,
    return: null,
  };
  const oFiFiber = {
    tag: 0,
    type: function oFi() {},
    memoizedProps: { tabs: [notificationsTabObj, settingsTabObj], activeTab: 0, bMenuVisible: false },
    child: notificationsFiber,
    sibling: null,
    return: null,
  };
  const qamRootFiber = {
    tag: 5,
    type: "div",
    memoizedProps: { id: "QuickAccess-Menu" },
    child: oFiFiber,
    sibling: null,
    return: null,
  };
  oFiFiber.return = qamRootFiber;
  notificationsFiber.return = oFiFiber;
  settingsFiber.return = oFiFiber;

  const qamDomElement = {
    __reactFiber$test123: qamRootFiber,
  };

  let qamMounted = mountQamImmediately;

  const DFL = {
    QuickAccessTab: { Notifications: 0, Settings: 4, Perf: 5, Decky: 999 },
    staticClasses: { Title: "StaticTitle" },
    PanelSection: ({ title, children }) => createElement("PanelSection", { title }, children),
    PanelSectionRow: ({ children }) => createElement("PanelSectionRow", {}, children),
    SliderField: (props) => createElement("SliderField", props),
    ToggleField: (props) => createElement("ToggleField", props),
    ButtonItem: (props) => createElement("ButtonItem", props),
    DropdownItem: (props) => createElement("DropdownItem", props),
    Field: (props) => createElement("Field", props),
    Router: { WindowStore: { SteamUIWindows: [] } },
    findSP: () => null,
    beforePatch,
    getGamepadNavigationTrees: () =>
      qamMounted ? [{ m_ID: "QuickAccess-NA", Root: { Element: qamDomElement } }] : [],
  };

  const apiConnection = {
    connect(version, pluginName) {
      assert.equal(pluginName, "Decky Brightness Control");
      return {
        _version: version,
        callable: (methodName) => async (...args) => {
          backendCalls.push({ method: methodName, args });
          if (methodName === "get_status" || methodName === "refresh_displays") {
            return {
              plugin_version: "1.2.0",
              backend_mode: "ddcutil",
              ddcutil_available: true,
              ddcutil_path: "/usr/bin/ddcutil",
              ddcutil_version: "3.0.2",
              i2c_devices_count: 14,
              is_root: true,
              displays: displays.map((d) => ({ ...d })),
              settings: { ...settings },
              last_detect_ts: Date.now() / 1000,
              last_error: null,
            };
          }
          if (methodName === "set_brightness") {
            return { ok: true, bus: args[0], brightness: args[1] };
          }
          if (methodName === "set_all_brightness") {
            return { ok: true, updated: [{ bus: 8, brightness: args[0] }] };
          }
          if (methodName === "update_settings") {
            Object.assign(settings, args[0]);
            return { ok: true, settings: { ...settings } };
          }
          return {};
        },
      };
    },
  };

  const sandboxWindow = {
    __DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit: apiConnection,
    LocalizationManager: {
      LocalizeString: (token) =>
        token === "#QuickAccess_Tab_Settings_Section_Brightness_Title" ? "Brillo" : token,
    },
  };

  const context = vm.createContext({
    window: sandboxWindow,
    globalThis: sandboxWindow,
    SP_REACT,
    DFL,
    navigator: { language: "es-ES" },
    console,
    setTimeout,
    clearTimeout,
    Date,
    Object,
    Array,
    Map,
    Set,
    Promise,
    Error,
    Math,
    Number,
    String,
    Boolean,
  });

  // Load real compiled ES module bundle by transforming `export default` for vm execution
  let code = fs.readFileSync(DIST_BUNDLE, "utf8");
  assert.ok(code.includes('const manifest = {"name":"Decky Brightness Control"}'));
  code = code.replace(/export\s*\{\s*index\s+as\s+default\s*\};?/, "globalThis.__PLUGIN_EXPORT__ = index;");
  vm.runInContext(code, context, { filename: "dist/index.js" });

  return {
    pluginFactory: sandboxWindow.__PLUGIN_EXPORT__,
    sFiMemo,
    originalSFiFn,
    settingsFiber,
    settingsAlternateFiber,
    settingsTabObj,
    notificationsTabObj,
    originalSettingsPanel,
    renderedTabs,
    backendCalls,
    mountQam: () => {
      qamMounted = true;
    },
  };
}

test("dist/index.js bundle integrity check", () => {
  assert.ok(fs.existsSync(DIST_BUNDLE), "dist/index.js must exist");
  const content = fs.readFileSync(DIST_BUNDLE, "utf8");
  assert.ok(content.includes('"Decky Brightness Control"'), "manifest name missing");
  assert.ok(!content.includes("require("), "bundle must not contain CommonJS require()");
});

test("patches Steam SimpleMemoComponent QAM Settings tab above Audio without mutating frozen props", async () => {
  const env = createMockSteamEnvironment();
  const plugin = env.pluginFactory();
  assert.equal(plugin.name, "Decky Brightness Control");

  // Wait a microtask for init()
  await new Promise((r) => setTimeout(r, 20));

  // Verify BOTH sFiMemo.type AND mounted SimpleMemoComponent fibers were patched
  assert.notEqual(env.sFiMemo.type, env.originalSFiFn, "sFiMemo.type should be patched");
  assert.equal(env.settingsFiber.type, env.sFiMemo.type, "mounted fiber.type should be synced");
  assert.equal(
    env.settingsAlternateFiber.type,
    env.sFiMemo.type,
    "mounted fiber.alternate.type should be synced"
  );

  // Simulate React calling patched SimpleMemoComponent for Settings tab with FROZEN props
  const frozenSettingsProps = Object.freeze({
    tab: env.settingsTabObj,
    activeTab: 4,
    bMenuVisible: true,
  });
  const result = env.settingsFiber.type(frozenSettingsProps);
  assert.equal(env.renderedTabs.length, 1);

  // Original frozen props untouched; wrapped panel passed to sFi -> cFi
  const passedTab = env.renderedTabs[0].tab;
  assert.notEqual(passedTab.panel, env.originalSettingsPanel, "Settings panel must be wrapped");
  assert.equal(passedTab.panel.props.originalPanel, env.originalSettingsPanel);

  // Render wrapper component: MUST place ErrorBoundary(QAMBrightnessSection) BEFORE originalPanel!
  const wrapperRendered = passedTab.panel.type(passedTab.panel.props);
  assert.equal(wrapperRendered.props.children.length, 2);
  assert.equal(wrapperRendered.props.children[1], env.originalSettingsPanel);

  // Render QAMBrightnessSection inside the wrapper and verify localized "Brillo" section & slider
  const qamSectionEl = wrapperRendered.props.children[0].props.children;
  const qamSectionRendered = qamSectionEl.type(qamSectionEl.props);
  assert.equal(qamSectionRendered.props["data-decky-brightness-section"], "true");
  const panelSection = qamSectionRendered.props.children[1];
  assert.equal(panelSection.props.title, "Brillo");

  // Simulate rapid slider drag (10 steps) and verify frontend coalescing sends final target 90
  const sliderRow = panelSection.props.children;
  const slider = sliderRow.props.children;
  assert.equal(slider.props.value, 45);
  for (let v = 50; v <= 90; v += 5) {
    slider.props.onChange(v);
  }
  await new Promise((r) => setTimeout(r, 120));
  const setCalls = env.backendCalls.filter((c) => c.method === "set_brightness");
  assert.equal(setCalls.length, 1, "rapid slider moves must coalesce into one RPC");
  assert.deepEqual(setCalls[0].args, [8, 90]);

  // Verify Notifications tab is NOT wrapped
  const frozenNotifProps = Object.freeze({
    tab: env.notificationsTabObj,
    activeTab: 0,
    bMenuVisible: true,
  });
  env.sFiMemo.type(frozenNotifProps);
  assert.equal(env.renderedTabs[1].tab.panel, env.notificationsTabObj.panel);

  // Verify double-wrap protection: calling patched sFi with already-wrapped tab must not nest twice
  env.sFiMemo.type({ tab: passedTab, activeTab: 4, bMenuVisible: true });
  assert.equal(env.renderedTabs[2].tab.panel, passedTab.panel);

  // Verify clean teardown on onDismantle()
  plugin.onDismantle();
  assert.equal(env.sFiMemo.type, env.originalSFiFn, "sFiMemo.type must be restored");
  assert.equal(env.settingsFiber.type, env.originalSFiFn, "fiber.type must be restored");
  assert.equal(
    env.settingsAlternateFiber.type,
    env.originalSFiFn,
    "fiber.alternate.type must be restored"
  );

  // After dismantle, QAMBrightnessSection renders null
  const afterDismantleRendered = qamSectionEl.type(qamSectionEl.props);
  assert.equal(afterDismantleRendered, null);
  assert.ok(result);
});

test("retries discovery cleanly if QAM mounts after plugin load", async () => {
  const env = createMockSteamEnvironment({ mountQamImmediately: false });
  const plugin = env.pluginFactory();
  assert.equal(env.sFiMemo.type, env.originalSFiFn);

  // Simulate Steam mounting QAM 200ms later
  setTimeout(() => env.mountQam(), 150);
  await new Promise((r) => setTimeout(r, 700));

  assert.notEqual(env.sFiMemo.type, env.originalSFiFn, "retry loop must discover and patch QAM");
  plugin.onDismantle();
  assert.equal(env.sFiMemo.type, env.originalSFiFn);
});
