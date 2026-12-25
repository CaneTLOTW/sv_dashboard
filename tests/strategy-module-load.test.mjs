import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import test from "node:test";

class TestHTMLElement {}
const registry = new Map();

globalThis.HTMLElement = TestHTMLElement;
globalThis.customElements = {
  get(name) {
    return registry.get(name);
  },
  define(name, ctor) {
    if (registry.has(name)) throw new Error(`duplicate custom element: ${name}`);
    registry.set(name, ctor);
  },
};
globalThis.window = { customStrategies: [] };
globalThis.document = {
  createElement() {
    return {};
  },
};

test("dashboard strategy module parses and registers its Home Assistant custom element", async () => {
  const moduleUrl = pathToFileURL(
    resolve("custom_components/sv_dashboard/static/sv_dashboard.js"),
  );
  moduleUrl.searchParams.set("test", `${Date.now()}`);

  await import(moduleUrl.href);

  assert.equal(
    typeof customElements.get("ll-strategy-dashboard-sv-dashboard"),
    "function",
  );
  assert.equal(
    typeof customElements.get("sv-dashboard-strategy-editor"),
    "function",
  );
  assert.ok(
    window.customStrategies.some(
      (strategy) => strategy.type === "sv-dashboard" && strategy.strategyType === "dashboard",
    ),
  );
});


test("charge limit controls use explicit domain-safe actions and preserve slider", async () => {
  const { chargeLimitCards } = await import("../custom_components/sv_dashboard/static/sv_dashboard.js");
  const strings = {chargeLimit:"Limit",chargeLimitEnabled:"Enabled"};
  const cards=chargeLimitCards({battery_charging_limit_number:"number.limit",battery_charging_limit_switch:"switch.limit",battery_charging_limit:"switch.limit"},strings,true);
  assert.equal(cards.length,2);
  assert.equal(cards[0].button_type,"slider");
  assert.equal(cards[0].tap_action.action,"more-info");
  assert.equal(cards[0].button_action.tap_action.action,"more-info");
  assert.equal(cards[1].entity,"switch.limit");
  assert.equal(cards[1].button_action.tap_action.action,"toggle");
  assert.deepEqual(chargeLimitCards({battery_charging_limit:"number.limit"},strings,true),[cards[0]]);
  assert.deepEqual(chargeLimitCards({battery_charging_limit:"switch.limit"},strings,true),[cards[1]]);
  assert.deepEqual(chargeLimitCards({battery_charging_limit_number:"switch.bad",battery_charging_limit_switch:"number.bad"},strings,true),[]);
  assert.deepEqual(chargeLimitCards({battery_charging_limit:"number.limit"},strings,false),[]);
});

test("registered Strategy returns a diagnostic setup view after failed card import", async () => {
  const Strategy = registry.get("ll-strategy-dashboard-sv-dashboard");
  assert.equal(typeof Strategy,"function");
  window.__svDashboardPackageReadiness=Promise.resolve(["charge-history-card.js"]);
  try {
    const result=await Strategy.generateDashboard({hass:{language:"en",states:{}},config:{}});
    assert.equal(result.views[0].path,"setup");
    assert.match(JSON.stringify(result),/charge-history-card\.js/);
    assert.match(JSON.stringify(result),/SV modules could not load/);
  } finally { delete window.__svDashboardPackageReadiness; }
});


test("native 80% limit is separate from software limit, uses domain-safe explicit buttons", async () => {
  const { nativeChargeLimitCard, chargeLimitCards } = await import("../custom_components/sv_dashboard/static/sv_dashboard.js");
  const mapped = {
    battery_charging_limit: "switch.software", battery_charging_limit_number: "number.software",
    battery_charging_limit_switch: "switch.software", battery_charging_limit_binary_sensor: "binary_sensor.native",
    charge_limit_on_button: "button.native_on", charge_limit_off_button: "button.native_off",
  };
  const states = {"binary_sensor.native": {state:"off"}, "button.native_on":{state:"unknown"}, "button.native_off":{state:"unknown"}};
  const strings = { chargeLimit:"Limit", chargeLimitEnabled:"Enabled" };
  const native = nativeChargeLimitCard(mapped, strings, true, states);
  assert.equal(native.entity, "binary_sensor.native");
  assert.equal(native.name, "Limit 80%");
  assert.equal(native.button_type, "state");
  assert.equal(native.button_action.tap_action.action, "more-info");
  assert.deepEqual(native.sub_button.map(b=>b.tap_action), [
    {action:"perform-action",perform_action:"button.press",target:{entity_id:"button.native_on"}},
    {action:"perform-action",perform_action:"button.press",target:{entity_id:"button.native_off"}},
  ]);
  assert.equal(chargeLimitCards(mapped, strings, true).length, 2);
  assert.equal(nativeChargeLimitCard(mapped, strings, false, states), null);
  assert.equal(nativeChargeLimitCard(mapped, strings, true, {}), null);
  assert.equal(nativeChargeLimitCard({battery_charging_limit:"number.software"}, strings, true, states), null);
  assert.equal(nativeChargeLimitCard(mapped, strings, true, {"binary_sensor.native":{state:"on"}}).sub_button.length, 0);
  assert.equal(nativeChargeLimitCard({...mapped,charge_limit_off_button:"switch.software"},strings,true,states).sub_button.length,1);
  assert.equal(nativeChargeLimitCard({battery_charging_limit:"binary_sensor.native",charge_limit_on:"button.native_on"},strings,true,states).sub_button.length,1);
  const readonly = nativeChargeLimitCard(mapped, strings, true, {"binary_sensor.native": {state:"unavailable"}});
  assert.equal(readonly.entity,"binary_sensor.native");
  assert.equal(readonly.sub_button.length,0);
});
