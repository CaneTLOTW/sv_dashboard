import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import test from "node:test";
import { FRONTEND_TEXT } from "../custom_components/sv_dashboard/static/i18n.js";

// Exercise the real dashboard generator; only Home Assistant's host surface is
// replaced. No source extraction, translated-string fallback or service mock
// implementation is used as the system under test.
const registry = new Map([
  ["bubble-card", class {}], ["button-card", class {}],
  ["map-card", class {}], ["layout-card", class {}],
]);
globalThis.HTMLElement = class {};
globalThis.customElements = {
  get: name => registry.get(name),
  define: (name, value) => registry.set(name, value),
};
globalThis.window = {
  location: new URL("http://localhost/vehicle-dashboard/wakeup"),
  history: { replaceState() {} }, customStrategies: [],
};
globalThis.document = { createElement: () => ({}) };
await import("../custom_components/sv_dashboard/static/sv_dashboard.js");
const Strategy = registry.get("ll-strategy-dashboard-sv-dashboard");
const STATUS = "sensor.sv_fixture_status";
const REMOTE = "binary_sensor.fixture_remote";
const TARGET = "/config/integrations/integration/stellantis_vehicles";
const makeState = (state, attributes = {}) => ({ state, attributes });

function fixture(language = "en", mapped = { remote_commands: REMOTE }, remote = "unavailable") {
  return {
    language,
    states: {
      [STATUS]: makeState("ready", {
        integration_domain: "sv_dashboard", entry_id: "fixture-entry",
        upstream_compatibility: { version_supported: true, version: "fixture" },
        entity_mapping: mapped, modules: { wakeup: true },
        capabilities: { electric_energy: false, fuel: false, charging: false, charge_history: false },
        metric_entities: {}, server_history_entities: {}, control_entities: {},
        notification_diagnostics: {
          heartbeat: "2026-12-16T08:30:00Z", heartbeat_source: "upstream_payload_timestamp",
        },
      }),
      [REMOTE]: makeState(remote),
    },
    callService() { throw new Error("Guidance must never send a command"); },
    callWS() { throw new Error("Guidance must never start authentication or query a vehicle"); },
  };
}

function findCards(view) {
  return (view.sections || []).flatMap(section => section.cards || []);
}

async function guidance(language = "en", mapped) {
  const dashboard = await Strategy.generate({ entry_id: "fixture-entry" }, fixture(language, mapped));
  const wakeup = dashboard.views.find(view => view.path === "wakeup");
  assert.ok(wakeup, "enabled Wake-up view must remain accessible without remote buttons");
  const cards = findCards(wakeup);
  const card = cards.find(value => value.type === "markdown" && value.content.includes(FRONTEND_TEXT.dashboard[language].remoteAccessTitle));
  assert.ok(card, "guidance must be part of the actual generated view");
  return { dashboard, cards, card };
}

// Home Assistant Markdown uses Jinja. Render the emitted template in the real
// Jinja sandbox against snapshots, so malformed syntax and stale-map logic fail
// here rather than being accepted by a source-regex assertion.
function renderCases(template, cases) {
  const python = String.raw`
import json, sys
from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment
request = json.load(sys.stdin)
template = ImmutableSandboxedEnvironment(undefined=StrictUndefined).from_string(request["template"])
results = []
for states in request["cases"]:
    def state_attr(entity_id, attribute):
        return states.get(entity_id, {}).get("attributes", {}).get(attribute)
    def is_state(entity_id, expected):
        return states.get(entity_id, {}).get("state", "unknown") == expected
    results.append(template.render(state_attr=state_attr, is_state=is_state))
json.dump(results, sys.stdout)
`;
  const result = spawnSync(process.env.SV_TEST_PYTHON || "python3", ["-c", python], {
    input: JSON.stringify({ template, cases }), encoding: "utf8",
  });
  assert.equal(result.status, 0, `Install tests/requirements.txt before running UI template tests:\n${result.stderr}`);
  return JSON.parse(result.stdout);
}

test("remote access navigation remains read-only in Wake-up and System settings", async () => {
  const { dashboard, cards, card } = await guidance("de", {});
  const system = dashboard.views.find(view => view.path === "system");
  for (const list of [cards, findCards(system)]) {
    const link = list.find(value => value.tap_action?.navigation_path === TARGET);
    assert.ok(link);
    assert.equal(link.tap_action.action, "navigate");
    assert.equal(link.name, FRONTEND_TEXT.dashboard.de.remoteAccessOpen);
    assert.equal(link.entity, undefined);
    assert.deepEqual(link.hold_action, { action: "none" });
    assert.deepEqual(link.double_tap_action, { action: "none" });
    assert.doesNotMatch(JSON.stringify(link), /button\.press|perform-action|call-service|auth\/login_flow/);
  }
  assert.equal(card.entity_id, undefined, "let HA track the current mapping and template dependencies");
  assert.ok(!cards.some(value => value.type === "button" && !value.tap_action && !value.entity));
});

test("fresh vehicle data does not hide unavailable remote access; reconnect clears the warning", async () => {
  for (const language of ["de", "en"]) {
    const { card } = await guidance(language);
    const text = FRONTEND_TEXT.dashboard[language];
    const snapshots = ["unavailable", "unknown", "off", "on"].map(remote => fixture(language, undefined, remote).states);
    const rendered = renderCases(card.content, snapshots);
    for (const output of rendered.slice(0, 3)) {
      assert.ok(output.includes(text.remoteAccessUnavailable));
      assert.ok(output.includes(text.remoteAccessRecovery));
      assert.ok(output.includes(text.remoteAccessCause));
      assert.match(output, /<ha-alert alert-type="warning">/);
    }
    const connected = rendered.at(-1);
    assert.ok(connected.includes(text.remoteAccessInfo));
    assert.ok(!connected.includes(text.remoteAccessUnavailable));
    assert.ok(!connected.includes(text.remoteAccessRecovery));
    assert.ok(!connected.includes(text.remoteAccessCause));
    assert.doesNotMatch(connected, /<ha-alert/);
  }
});

test("the same rendered card follows remapped remote entities after reauthentication", async () => {
  const { card } = await guidance();
  const newRemote = "binary_sensor.reconnected_remote";
  const remapped = fixture("en", { remote_commands: newRemote }, "unavailable").states;
  remapped[newRemote] = makeState("on");
  const absentEntity = fixture().states;
  delete absentEntity[REMOTE];
  const missing = fixture("en", {}).states;
  const malformed = fixture("en", { remote_commands: [] }).states;
  const loadedLate = { ...fixture().states, [STATUS]: makeState("unavailable") };
  const [healthy, absent, unmapped, invalid, loading] = renderCases(card.content, [remapped, absentEntity, missing, malformed, loadedLate]);
  assert.doesNotMatch(healthy, /<ha-alert/);
  assert.ok(absent.includes(FRONTEND_TEXT.dashboard.en.remoteAccessUnavailable));
  for (const output of [unmapped, invalid, loading]) {
    assert.ok(output.includes(FRONTEND_TEXT.dashboard.en.remoteAccessUnmapped));
    assert.ok(!output.includes(FRONTEND_TEXT.dashboard.en.remoteAccessUnavailable));
    assert.match(output, /<ha-alert alert-type="info">/);
  }
});

test("individual climate-button availability is not diagnosed as an authentication failure", async () => {
  const { card } = await guidance();
  const states = fixture("en", { remote_commands: REMOTE, preconditioning_start: "button.fixture_start" }, "on").states;
  states["button.fixture_start"] = makeState("unavailable");
  const [output] = renderCases(card.content, [states]);
  assert.doesNotMatch(output, /<ha-alert/);
  assert.ok(!output.includes(FRONTEND_TEXT.dashboard.en.remoteAccessRecovery));
});

test("all 18 locales render the guidance without falling back to English", async () => {
  const keys = ["remoteAccessTitle", "remoteAccessInfo", "remoteAccessUnmapped", "remoteAccessUnavailable", "remoteAccessRecovery", "remoteAccessCause", "remoteAccessOpen"];
  for (const language of Object.keys(FRONTEND_TEXT.dashboard)) {
    const { card } = await guidance(language);
    const strings = FRONTEND_TEXT.dashboard[language];
    for (const key of keys) {
      assert.ok(strings[key]?.trim(), `${language}/${key}`);
      if (language !== "en") assert.notEqual(strings[key], FRONTEND_TEXT.dashboard.en[key], `${language}/${key} must be explicitly translated`);
    }
    const [output] = renderCases(card.content, [fixture(language).states]);
    assert.ok(output.includes(strings.remoteAccessRecovery));
    assert.ok(output.includes(strings.remoteAccessCause));
  }
});
