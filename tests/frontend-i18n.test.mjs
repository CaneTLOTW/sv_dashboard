import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

import {
  FRONTEND_TEXT,
  languageFor,
  localeFor,
} from "../custom_components/sv_dashboard/static/i18n.js";
import { EXTRA_FRONTEND_TEXT as WESTERN_TEXT } from "../custom_components/sv_dashboard/static/i18n-extra-west.js";
import { EXTRA_FRONTEND_TEXT as NORTHERN_TEXT } from "../custom_components/sv_dashboard/static/i18n-extra-north.js";
import { EXTRA_FRONTEND_TEXT as EASTERN_TEXT } from "../custom_components/sv_dashboard/static/i18n-extra-east.js";
import { ADVANCED_FRONTEND_TEXT as WESTERN_ADVANCED } from "../custom_components/sv_dashboard/static/i18n-advanced-west.js";
import { ADVANCED_FRONTEND_TEXT as NORTHERN_ADVANCED } from "../custom_components/sv_dashboard/static/i18n-advanced-north.js";
import { ADVANCED_FRONTEND_TEXT as EASTERN_ADVANCED } from "../custom_components/sv_dashboard/static/i18n-advanced-east.js";

const read = (path) => fs.readFileSync(new URL(path, import.meta.url), "utf8");
const runtimeSource = read("../custom_components/sv_dashboard/static/i18n.js");
const trip = read("../custom_components/sv_dashboard/static/trip-history-card.js");
const charge = read("../custom_components/sv_dashboard/static/charge-history-card.js");
const vehicle = read("../custom_components/sv_dashboard/static/vehicle-overview-card.js");
const dualEnergy = read("../custom_components/sv_dashboard/static/dual-energy-overview-card.js");
const strategy = read("../custom_components/sv_dashboard/static/sv_dashboard.js");
const audit = read("../custom_components/sv_dashboard/static/vehicle-audit-card.js");
const diagnostics = read("../custom_components/sv_dashboard/static/vehicle-diagnostics-card.js");

const LANGUAGES = [
  "de", "en", "fr", "it", "es", "pt", "nl", "da", "nb", "sv", "fi", "pl", "cs", "sk", "hu", "ro", "sl", "hr",
];
const EXTRA_LANGUAGES = LANGUAGES.filter((language) => !["de", "en", "fr"].includes(language));
const NAMESPACES = ["tripHistory", "chargeHistory", "vehicleOverview", "dashboard", "dualEnergyOverview", "fuelHistory", "vehicleAudit", "vehicleDiagnostics"];
// These keys are intentionally composed in i18n.js from complete explicit
// 18-language tables rather than duplicated across the regional source files.
const CAPABILITY_EXCEPTIONS = {
  tripHistory: new Set(["reconstructedGap", "localGapRecovery"]),
  chargeHistory: new Set(["sessionSegments", "sessionPauses", "sessionElapsed", "sessionPlugTime"]),
  dashboard: new Set([
    "remoteAccessTitle", "remoteAccessInfo", "remoteAccessUnmapped", "remoteAccessUnavailable", "remoteAccessRecovery", "remoteAccessCause", "remoteAccessOpen",
    "packageLoadFailed",
    "departureStatus_missed", "departureStatus_recent", "departurePreparation", "departureDataAge",
    "departureQuickTitle", "departureQuickToday", "departureQuickTomorrow", "departureQuickSave", "departureQuickPast", "departureQuickDuplicate",
    "departureLiveTitle", "departureLiveNote", "departureLiveConditions", "departureExecutionLog", "departureStatus_claimed", "departureStatus_submitted", "departureStatus_confirmed", "departureStatus_unconfirmed", "departureStatus_failed", "departureStatus_unavailable", "departureStatus_stale", "departureStatus_engine", "departureStatus_already_active", "departureStatus_unknown", "departureStatus_soc", "departureStatus_plug", "departureStatus_temperature", "departureStatus_overlap",
    "departureReminderTitle", "departureReminderEnabled", "departureReminderTime", "departureReminderNote", "departureReminderThreshold", "departureConfiguration", "departureClimateMinSoc", "departureClimateMinNote", "departureSocUsage", "departureSocPoints", "departureSocPending", "departureSocUnavailable", "departureReminderSent", "departureReminderAttempt",
    "departureTitle", "departurePreview", "departureRefresh", "departureNext", "departureStart", "departurePastStart", "departureEmpty", "departureProfiles", "departureOverride", "departureAll", "departureExpired", "departureActive", "departureInactive", "departureDisable", "departureEnable", "departureEdit", "departureConfirmDelete", "departureCancel", "departureDelete", "departureNew", "departureName", "departureRepeat", "departureWeekly", "departureOnce", "departureTime", "departureDate", "departureNone", "departureLead", "departureMinSoc", "departureBelow", "departureTarget", "departurePlugged", "departureConditionsNote", "departureSave", "departureCalendar", "departureSkipped", "departureDst", "departureError", "rangeCalcLowC3Title",
    "rangeCalcTitle", "rangeCalcTarget", "rangeCalcReserve", "rangeCalcReset", "rangeCalcSettings", "rangeCalcCapacity", "rangeCalcBasis", "rangeCalcCurrent", "rangeCalcNew", "rangeCalcExtra", "rangeCalcReference", "rangeCalcCapacityNote", "rangeCalcFitted", "rangeCalcScenario", "rangeCalcFitNote", "rangeCalcScenarioNote", "rangeCalcRange", "rangeCalcArrival", "rangeCalcStop", "rangeCalcPossible", "rangeCalcEnergy", "rangeCalcRunning", "rangeCalcWarmup", "rangeCalcShortfall", "rangeCalcUncertain", "rangeCalcMissing", "rangeCalcWarning", "rangeCalcLowTitle", "rangeCalcLowGeneral", "rangeCalcLowC3",
    "monthlyConsumptionTitle", "monthlyAmbient", "monthlyEnergyCoverage", "monthlyTemperatureCoverage", "monthlyEstimatedShare", "monthlyNoData", "monthlyMethod", "monthlyDetails", "monthlyWinterTitle", "monthlyWinterText", "monthlyExample", "monthlySource",
    "climateUnavailable", "climatePending", "climateNotConfirmed", "climateLowSoc", "chargePaused",
    "periodicWakeup",
    "wakeupInterval",
    "wakeupsToday",
    "lastWakeup",
    "lastVehicleData",
    "lastProbe",
    "homeZones",
    "wakeupActivity24h",
    "restoreNotificationDefaults",
    "reachability",
    "consumptionReserves",
    "remainingBatteryEnergy",
    "trailingElectricConsumption",
    "remainingFuel",
    "trailingFuelConsumption",
  ]),
};
const baseCatalogs = Object.assign({}, WESTERN_TEXT, NORTHERN_TEXT, EASTERN_TEXT);
const advancedCatalogs = Object.assign({}, WESTERN_ADVANCED, NORTHERN_ADVANCED, EASTERN_ADVANCED);

function placeholders(value) {
  return [...String(value).matchAll(/\{([A-Za-z0-9_]+)\}/g)].map((match) => match[1]).sort();
}

function canonicalKeys(namespace) {
  return Object.keys(FRONTEND_TEXT[namespace].en).sort();
}

test("runtime wires all advanced catalogs with the release cache key", () => {
  for (const region of ["west", "north", "east"]) {
    assert.match(runtimeSource, new RegExp(`i18n-advanced-${region}\\.js\\?v=0\\.7\\.3-beta\\.29`));
  }
  assert.match(runtimeSource, /i18n-core\.js\?v=0\.7\.3-beta\.29/);
});

test("locale resolver accepts regional variants and safe fallbacks", () => {
  assert.equal(languageFor({ language: "fr-FR" }), "fr");
  assert.equal(languageFor({ language: "de-AT" }), "de");
  assert.equal(languageFor({ language: "nb-NO" }), "nb");
  assert.equal(languageFor({ language: "no-NO" }), "nb");
  assert.equal(languageFor({ language: "xx-YY" }), "en");
  assert.equal(localeFor({ language: "fr-FR" }), "fr-FR");
  assert.equal(localeFor({ language: "nb-NO" }), "nb-NO");
});

test("all 18 runtime catalogs have exact EN key parity, non-empty values and placeholder parity", () => {
  for (const namespace of NAMESPACES) {
    const english = FRONTEND_TEXT[namespace].en;
    const keys = canonicalKeys(namespace);
    for (const language of LANGUAGES) {
      const translated = FRONTEND_TEXT[namespace][language];
      assert.ok(translated, `missing ${language}/${namespace}`);
      assert.deepEqual(Object.keys(translated).sort(), keys, `key mismatch ${language}/${namespace}`);
      for (const key of keys) {
        assert.equal(typeof translated[key], "string", `non-string ${language}/${namespace}.${key}`);
        assert.ok(translated[key].trim(), `empty ${language}/${namespace}.${key}`);
        assert.deepEqual(
          placeholders(translated[key]),
          placeholders(english[key]),
          `placeholder mismatch ${language}/${namespace}.${key}`,
        );
      }
    }
  }
});

test("public picker names distinguish compact and dual-energy overviews in all 18 languages", () => {
  for (const language of LANGUAGES) {
    const compact = FRONTEND_TEXT.vehicleOverview[language];
    const dual = FRONTEND_TEXT.dualEnergyOverview[language];
    assert.ok(compact.cardName?.trim(), `missing compact card name for ${language}`);
    assert.ok(dual.cardName?.trim(), `missing dual-energy card name for ${language}`);
    assert.notEqual(compact.cardName, dual.cardName, `picker names collide for ${language}`);
    assert.ok(compact.cardDescription?.trim(), `missing compact card description for ${language}`);
    assert.ok(dual.cardDescription?.trim(), `missing dual-energy card description for ${language}`);
  }
  assert.equal(FRONTEND_TEXT.vehicleOverview.de.cardName, "SV Fahrzeugübersicht (kompakt)");
  assert.equal(FRONTEND_TEXT.dualEnergyOverview.de.cardName, "SV Fahrzeugübersicht – Dual Energy");
  assert.equal(FRONTEND_TEXT.vehicleOverview.en.cardName, "SV vehicle overview (compact)");
  assert.equal(FRONTEND_TEXT.dualEnergyOverview.en.cardName, "SV vehicle overview – Dual Energy");
  assert.equal(FRONTEND_TEXT.vehicleOverview.fr.cardName, "Vue d’ensemble du véhicule SV (compacte)");
  assert.equal(FRONTEND_TEXT.dualEnergyOverview.fr.cardName, "Vue d’ensemble du véhicule SV – Double énergie");
});

test("owner-reviewed German Dual-Energy wording is resolved by the shared i18n layer", () => {
  const text = FRONTEND_TEXT.dualEnergyOverview.de;
  assert.equal(text.fuel, "Kraftstoff");
  assert.equal(text.fuelRange, "Kraftstoffreichweite");
  assert.equal(text.tripEnergy, "Verbraucht");
  assert.doesNotMatch(runtimeSource, /dualEnergyTerms/);
});

test("15 extra languages explicitly provide every overlay-owned EN key before runtime fallback", () => {
  const coreOwnedNamespaces = new Set(["dualEnergyOverview", "fuelHistory", "vehicleAudit", "vehicleDiagnostics"]);
  for (const language of EXTRA_LANGUAGES) {
    for (const namespace of NAMESPACES) {
      if (coreOwnedNamespaces.has(namespace)) continue;
      const provided = {
        ...(baseCatalogs[language]?.[namespace] || {}),
        ...(advancedCatalogs[language]?.[namespace] || {}),
      };
      const exceptions = CAPABILITY_EXCEPTIONS[namespace] || new Set();
      const required = canonicalKeys(namespace).filter((key) => !exceptions.has(key)).sort();
      const ordinaryProvided = Object.keys(provided).filter((key) => !exceptions.has(key)).sort();
      assert.deepEqual(ordinaryProvided, required, `source coverage mismatch ${language}/${namespace}`);
      for (const key of required) {
        assert.ok(String(provided[key]).trim(), `empty source ${language}/${namespace}.${key}`);
      }
    }
  }
});

test("capability labels are sourced from the language catalogs for every language", () => {
  assert.doesNotMatch(runtimeSource, /CAPABILITY_LABELS/);
  for (const language of LANGUAGES) {
    assert.ok(FRONTEND_TEXT.vehicleOverview[language].fuel?.trim(), `missing ${language} vehicleOverview.fuel`);
    for (const key of ["fuel", "fuelRange", "fuelConsumption"]) {
      assert.ok(FRONTEND_TEXT.dashboard[language][key]?.trim(), `missing ${language} dashboard.${key}`);
    }
  }
});

test("dual-energy reserves and Fuel History semantics are localized", () => {
  for (const language of LANGUAGES) {
    const dashboard = FRONTEND_TEXT.dashboard[language];
    for (const key of ["consumptionReserves", "remainingBatteryEnergy", "trailingElectricConsumption", "remainingFuel", "trailingFuelConsumption"]) {
      assert.ok(dashboard[key]?.trim(), `missing ${language} dashboard.${key}`);
    }
    assert.match(FRONTEND_TEXT.fuelHistory[language].hint, /./);
  }
  const french = FRONTEND_TEXT.fuelHistory.fr;
  assert.doesNotMatch(
    [french.cardName, french.cardDescription, french.title, french.empty, french.loading, french.error, french.hint].join(" "),
    /\bplein(?:s)?\b/i,
  );
  assert.match(french.title, /ravitaillement/i);
  assert.match(FRONTEND_TEXT.fuelHistory.en.hint, /estimated/i);
  assert.match(FRONTEND_TEXT.fuelHistory.de.hint, /abgeleitet/i);
  assert.doesNotMatch(FRONTEND_TEXT.fuelHistory.de.hint, /≈|markiert/i);
});

test("long-label smoke coverage remains present for DE, FR and PL", () => {
  for (const language of ["de", "fr", "pl"]) {
    for (const [namespace, key] of [
      ["dashboard", "longTermStatistics"],
      ["dashboard", "notificationSettings"],
      ["dashboard", "vehicleMaintenanceData"],
      ["vehicleOverview", "cardDescription"],
    ]) {
      assert.ok(FRONTEND_TEXT[namespace][language][key]?.trim(), `missing long-label smoke key ${language}/${namespace}.${key}`);
    }
  }
});

test("trip and charge cards use HA locale when language is automatic", () => {
  for (const source of [trip, charge]) {
    assert.match(source, /_i18nContext\(\)/);
    assert.match(source, /return explicit \? \{ language: explicit \} : \(this\._hass \|\| this\._config\)/);
    assert.match(source, /this\._hass \|\| this\._config/);
    assert.doesNotMatch(source, /const de =|\$\{de \?/);
  }
});

test("localized custom cards consume catalog keys instead of hard-coded German UI text", () => {
  assert.match(trip, /text\.compactFilterNote/);
  assert.match(trip, /text\.visibleTrips/);
  assert.match(trip, /text\.reconstructedGap/);
  assert.match(charge, /text\.batteryEnergy/);
  assert.match(charge, /text\.reconstructedHint/);
  assert.match(vehicle, /textFor\(hass, "vehicleOverview"\)/);
  assert.doesNotMatch(vehicle, /Wird geladen|In Fahrt|mehrere Fahrzeuge gefunden|Fahrzeug auswählen/);
});

test("dual-energy hero follows the shared 18-language runtime contract", () => {
  assert.match(dualEnergy, /_i18nContext\(\)/);
  assert.match(dualEnergy, /textFor\(this\._i18nContext\(\), "dualEnergyOverview"\)/);
  assert.match(dualEnergy, /textFor\(this\._i18nContext\(\), "dashboard"\)/);
  assert.match(dualEnergy, /localeFor\(this\._i18nContext\(\)\)/);
  assert.match(dualEnergy, /dashboardText\.startClimate/);
  assert.match(dualEnergy, /const fallback = \(index\) => `\$\{text\.vehicle\} \$\{index \+ 1\}`/);
  for (const key of ["battery", "fuel", "chargePower", "fuelConsumption", "charging", "driving", "plugged"]) {
    assert.match(dualEnergy, new RegExp(`text\\.${key}`), `dual energy card does not consume ${key}`);
  }
  assert.match(dualEnergy, /dashboardText\.range/);
  assert.doesNotMatch(dualEnergy, /text\.(electricRange|fuelRange)/);
  assert.doesNotMatch(dualEnergy, /text\.tripEnergy/);
  assert.doesNotMatch(dualEnergy, /aria-label="AC"|title="AC"|`Vehicle \$\{index \+ 1\}`/);
  assert.doesNotMatch(dualEnergy, /E-Reichweite|Tankreichweite|Ladeleistung|Kraftstoffverbrauch|In Fahrt|Eingesteckt/);
});

test("vehicle audit card consumes its localized namespace", () => {
  assert.match(audit, /textFor\(this\._hass \|\| \{\}, "vehicleAudit"\)/);
  assert.match(audit, /text\.run/);
  assert.match(audit, /text\.download/);
  assert.match(audit, /text\.copy/);
  assert.doesNotMatch(audit, /Audit starten|Run audit|Lancer l’audit/);
});

test("vehicle diagnostics card consumes its 18-language namespace", () => {
  assert.match(diagnostics, /textFor\(this\._hass \|\| \{\}, "vehicleDiagnostics"\)/);
  for (const language of LANGUAGES) {
    assert.ok(FRONTEND_TEXT.vehicleDiagnostics[language].rawCodeNotRecorded, `missing ${language} raw-code limitation`);
    assert.ok(FRONTEND_TEXT.vehicleDiagnostics[language].telemetryEvidence, `missing ${language} telemetry label`);
  }
});

test("trip history provenance copy distinguishes server telemetry from SOC fallback", () => {
  for (const language of LANGUAGES) {
    const intro = FRONTEND_TEXT.dashboard[language].tripHistoryIntro;
    assert.ok(intro?.trim(), `missing ${language} dashboard.tripHistoryIntro`);
  }
  assert.match(FRONTEND_TEXT.dashboard.en.tripHistoryIntro, /direct server value/i);
  assert.match(FRONTEND_TEXT.dashboard.en.tripHistoryIntro, /SOC only when/i);
  assert.match(FRONTEND_TEXT.dashboard.fr.tripHistoryIntro, /valeur directe fiable du serveur/i);
  assert.match(FRONTEND_TEXT.dashboard.fr.tripHistoryIntro, /SOC que si/i);
  assert.match(FRONTEND_TEXT.dashboard.de.tripHistoryIntro, /direkt aus der Serverhistorie/i);
  assert.match(FRONTEND_TEXT.dashboard.de.tripHistoryIntro, /konsistenten SOC-Daten/i);
});

test("dashboard strategy uses catalog strings without binary German branches", () => {
  assert.doesNotMatch(strategy, /language\(hass\) === "de"/);
  for (const key of [
    "vehicleMaintenanceData", "maintenance", "brand",
    "chargeLimitEnabled", "serviceBattery", "tripHistoryIntro", "syncServerHistory",
    "privacySharing", "privacyDataSharing", "refreshInterval", "correctBatteryValues",
    "abrpLiveData", "strategyEditorDescription",
  ]) {
    assert.match(strategy, new RegExp(`strings\\.${key}`));
  }
  assert.doesNotMatch(strategy, /Zeit unbekannt|seit gerade eben|Verbunden|Getrennt|ABRP Live-Daten/);
});


test("range and DC comparison labels cover every supported language", async () => {
  const { RANGE_CHARGE_TEXT } = await import("../custom_components/sv_dashboard/static/i18n-range-charge.js");
  assert.deepEqual(Object.keys(RANGE_CHARGE_TEXT).sort(), [...LANGUAGES].sort());
  const keys = Object.keys(RANGE_CHARGE_TEXT.en).sort();
  for (const language of LANGUAGES) {
    assert.deepEqual(Object.keys(RANGE_CHARGE_TEXT[language]).sort(), keys);
    for (const value of Object.values(RANGE_CHARGE_TEXT[language])) assert.ok(typeof value === "string" && value.trim());
  }
});
