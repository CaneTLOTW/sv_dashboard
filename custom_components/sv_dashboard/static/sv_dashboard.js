/* SV Dashboard Community Dashboard strategy.
 *
 * This file deliberately generates only safe, mapped entity IDs from the
 * status entity created by the backend config entry. It never derives IDs from
 * VINs or friendly names.
 */
import { languageFor, localeFor, textFor } from "./i18n.js?v=0.7.3-beta.29";
import { climatePresentation } from "./climate-presentation-core.js?v=0.7.3-beta.29";

const STRATEGY_TYPE = "sv-dashboard";
const STATUS_DOMAIN = "sv_dashboard";
const LONG_TERM_STATISTICS_DAYS = 3650;
const CHARGE_SELECTION_QUERY_PARAM = "sv_charge";
const REQUIRED_ELEMENTS = [
  ["bubble-card", "Bubble Card"],
  ["button-card", "Button Card"],
  ["map-card", "ha-map-card"],
  ["layout-card", "layout-card"],
];

function language(hass) {
  return languageFor(hass);
}

function t(hass) {
  return textFor(hass, "dashboard");
}

function markdown(content) {
  return { type: "markdown", content };
}

function setupDashboard(hass, title, body) {
  return {
    title: t(hass).name,
    icon: "mdi:car",
    views: [{
      title,
      path: "setup",
      icon: "mdi:car-cog",
      type: "sections",
      max_columns: 1,
      sections: [{
        type: "grid",
        cards: [
          { type: "heading", heading: title, icon: "mdi:car-cog", heading_style: "title" },
          markdown(body),
        ],
      }],
    }],
  };
}

function getStatusEntities(hass, entryId) {
  return Object.entries(hass.states).filter(([entityId, state]) => {
    const attributes = state.attributes || {};
    return (
      entityId.startsWith("sensor.") &&
      attributes.integration_domain === STATUS_DOMAIN &&
      typeof attributes.entity_mapping === "object" &&
      (!entryId || attributes.entry_id === entryId)
    );
  });
}

function getMetricEntity(hass, entryId, metricKey) {
  return Object.entries(hass.states).find(([, state]) => {
    const attributes = state.attributes || {};
    return attributes.integration_domain === STATUS_DOMAIN &&
      attributes.entry_id === entryId &&
      attributes.metric_key === metricKey;
  })?.[0];
}

// Domain-qualified entities take precedence; legacy mappings are only
// accepted for the matching domain. A number must never receive toggle.
export function chargeLimitCards(mapped, strings, supportsCharging) {
  if (!supportsCharging) return [];
  const domain = (value, prefix) => typeof value === "string" && value.startsWith(prefix + ".");
  const legacy = mapped.battery_charging_limit;
  const number = [mapped.battery_charging_limit_number, legacy].find(value => domain(value, "number"));
  const toggle = [mapped.battery_charging_limit_switch, legacy].find(value => domain(value, "switch"));
  const cards = [];
  if (number) cards.push({
    type: "custom:bubble-card", card_type: "button", button_type: "slider",
    entity: number, name: strings.chargeLimit, icon: "mdi:battery-charging-80",
    show_state: true, force_icon: true,
    tap_action: { action: "more-info" },
    button_action: { tap_action: { action: "more-info" } },
  });
  if (toggle) cards.push({
    type: "custom:bubble-card", card_type: "button", button_type: "switch",
    entity: toggle, name: strings.chargeLimitEnabled, icon: "mdi:battery-lock",
    show_state: true, force_icon: true, grid_options: { columns: 6 },
    tap_action: { action: "toggle" },
    button_action: { tap_action: { action: "toggle" } },
  });
  return cards;
}

// The native PSA limit is a vehicle-reported binary sensor plus two remote
// buttons (daily/trip), NOT the software-enforced number/switch pair above.
// Registry presence and domain are authoritative; never invent capability from
// model names. An unavailable state is displayed by HA without a fake toggle.
export function nativeChargeLimitCard(mapped, strings, supportsCharging, states = {}) {
  if (!supportsCharging) return null;
  const resolve = (values, domain) => values.find(id =>
    typeof id === "string" && id.startsWith(domain + ".") && Object.hasOwn(states, id));
  const status = resolve([mapped.battery_charging_limit_binary_sensor, mapped.battery_charging_limit], "binary_sensor");
  if (!status) return null;
  const actions = [
    [resolve([mapped.charge_limit_on_button, mapped.charge_limit_on], "button"), "mdi:battery-lock"],
    [resolve([mapped.charge_limit_off_button, mapped.charge_limit_off], "button"), "mdi:battery-lock-open"],
  ].filter(([entity]) => entity).map(([entity, icon]) => ({
    entity, icon, show_state: false, show_name: false, show_background: true,
    // These are explicit remote button presses; the binary sensor is read-only.
    tap_action: { action: "perform-action", perform_action: "button.press", target: { entity_id: entity } },
    hold_action: { action: "more-info" },
  }));
  return {
    type: "custom:bubble-card", card_type: "button", button_type: "state",
    entity: status, name: strings.chargeLimit + " 80%", icon: "mdi:battery-lock",
    show_state: true, force_icon: true, card_layout: "large",
    tap_action: { action: "more-info" },
    button_action: { tap_action: { action: "more-info" } },
    sub_button: actions, grid_options: { columns: "full" },
  };
}

// Navigation only: authentication and remote authorization belong to Stellantis
// Vehicles. Never start a config flow or send a vehicle command from this hint.
function stellantisIntegrationLink(strings) {
  return {
    type: "button",
    name: strings.remoteAccessOpen,
    icon: "mdi:account-key-outline",
    show_state: false,
    tap_action: {
      action: "navigate",
      navigation_path: "/config/integrations/integration/stellantis_vehicles",
    },
    hold_action: { action: "none" },
    double_tap_action: { action: "none" },
    grid_options: { columns: "full" },
  };
}

function remoteAccessCards(statusEntity, strings) {
  // HA tracks these template dependencies, including a changed entity mapping
  // after reauthentication. Do not freeze the initial mapping or infer OAuth,
  // subscription or vehicle-command capability from this connectivity state.
  const content = `### ${strings.remoteAccessTitle}

${strings.remoteAccessInfo}

{% set registry = state_attr(${JSON.stringify(statusEntity)}, 'entity_mapping') %}
{% set remote_entity = registry.get('remote_commands') if registry is mapping else none %}
{% set remote_known = remote_entity is string and remote_entity %}
{% if not remote_known %}
<ha-alert alert-type="info">${strings.remoteAccessUnmapped}</ha-alert>
{% elif not is_state(remote_entity, 'on') %}
<ha-alert alert-type="warning">${strings.remoteAccessUnavailable}</ha-alert>
{% endif %}
{% if not remote_known or not is_state(remote_entity, 'on') %}

${strings.remoteAccessRecovery}

${strings.remoteAccessCause}
{% endif %}`;
  return [
    { type: "markdown", content, grid_options: { columns: "full" } },
    stellantisIntegrationLink(strings),
  ];
}

class SvDashboardStrategy extends HTMLElement {
  static get configRequired() {
    return true;
  }

  static getConfigElement() {
    return document.createElement("sv-dashboard-strategy-editor");
  }

  static getCreateSuggestions() {
    return { title: "SV Dashboard", icon: "mdi:car" };
  }

  static async generateDashboard({ hass, config }) {
    const readiness = typeof window !== "undefined"
      ? window.__svDashboardDependencyReadiness
      : null;
    if (readiness && typeof readiness.then === "function") {
      await readiness;
    }
    const packages = typeof window !== "undefined" ? window.__svDashboardPackageReadiness : null;
    if (packages && typeof packages.then === "function") {
      const failed = await packages;
      if (failed.length) {
        const strings = t(hass);
        return setupDashboard(hass, strings.setup, `## ${strings.packageLoadFailed}\n\n- ${failed.join("\n- ")}`);
      }
    }
    const strategyConfig = config?.strategy?.options ?? config?.strategy ?? config ?? {};
    return SvDashboardStrategy.generate(strategyConfig, hass);
  }

  static async generate(config, hass) {
    if (typeof window !== "undefined" && !/\/charging\/?$/.test(window.location.pathname || "")) {
      const currentUrl = new URL(window.location.href);
      if (currentUrl.searchParams.has(CHARGE_SELECTION_QUERY_PARAM)) {
        currentUrl.searchParams.delete(CHARGE_SELECTION_QUERY_PARAM);
        window.history.replaceState(null, "", `${currentUrl.pathname}${currentUrl.search}${currentUrl.hash}`);
      }
    }

    const strings = t(hass);
    const candidates = getStatusEntities(hass, config.entry_id);
    if (candidates.length === 0) {
      return setupDashboard(hass, strings.setup, `## ${strings.noVehicle}\n\n${strings.configure}`);
    }
    if (candidates.length > 1 && !config.entry_id) {
      return setupDashboard(hass, strings.setup, `## ${strings.multipleVehicles}\n\n${strings.configure}`);
    }

    const [statusEntity, statusState] = candidates[0];
    const attributes = statusState.attributes || {};
    const compatibility = attributes.upstream_compatibility || {};
    if (compatibility.version_supported !== true) {
      return setupDashboard(
        hass,
        strings.setup,
        `## ${strings.upstreamIncompatible
          .replace("{minimum}", compatibility.minimum_version || "—")
          .replace("{installed}", compatibility.version || "—")}`,
      );
    }

    const missing = REQUIRED_ELEMENTS
      .filter(([element]) => !customElements.get(element))
      .map(([, name]) => name);
    if (missing.length) {
      return setupDashboard(
        hass,
        strings.dependencies,
        `## ${strings.dependencies}\n\n${strings.install}\n\n- ${missing.join("\n- ")}`,
      );
    }

    const tracker = attributes.vehicle_tracker;
    const modules = attributes.modules || {};
    const historyHours = Math.min(
      8760,
      Math.max(24, Number(attributes.history_window_hours ?? modules.history_hours) || 2160),
    );
    const dashboardBasePath = (() => {
      const pathname = window.location.pathname || "";
      const parts = pathname.split("/").filter(Boolean);
      return parts.length > 1 ? `/${parts.slice(0, -1).join("/")}` : "";
    })();
    const chargeViewPath = `${dashboardBasePath}/charging`;
    const statisticsViewPath = `${dashboardBasePath}/statistics`;
    const chargeSelectionKey = `sv_dashboard_charge_selection_${attributes.entry_id}`;
    const gpsDateStorageKey = `sv_dashboard:gps_date:${attributes.entry_id || "default"}`;
    const mapped = attributes.entity_mapping || {};
    const mappedEntityCount = Object.keys(mapped).length;
    const controls = attributes.control_entities || {};
    const metric = (key) => attributes.metric_entities?.[key] || getMetricEntity(hass, attributes.entry_id, key);
    const serverHistoryEntity = (key) => attributes.server_history_entities?.[key];
    const serverTripEntity = serverHistoryEntity("server_trip_history");
    const serverGpsEntity = serverHistoryEntity("server_gps_history");
    const serverChargeEntity = serverHistoryEntity("server_charge_history");
    const entity = (key) => mapped[key];
    const control = (key) => controls[key];
    const refreshIntervalPreset = control("refresh_interval_preset") || Object.entries(hass.states).find(
      ([entityId, state]) =>
        entityId.startsWith("select.") &&
        state?.attributes?.integration_domain === STATUS_DOMAIN &&
        state?.attributes?.entry_id === attributes.entry_id &&
        state?.attributes?.target_entity_id === entity("refresh_interval")
    )?.[0];
    const capabilities = attributes.capabilities || {};
    const powertrain = attributes.powertrain || "unknown";
    const supportsElectric = capabilities.electric_energy ?? Boolean(entity("battery"));
    const supportsFuel = capabilities.fuel ?? Boolean(entity("fuel"));
    const supportsCharging = capabilities.charging ?? Boolean(entity("battery_charging"));
    const supportsChargeHistory = capabilities.charge_history ?? (supportsCharging && Boolean(entity("battery")));
    const supportsDualEnergy = supportsElectric && supportsFuel;
    const vehicleIcon = supportsElectric ? "mdi:car-electric" : "mdi:car";
    const present = (cards) => cards.filter(Boolean);
    const literalText = (value) => JSON.stringify(String(value));
    const jinjaText = (value) => String(value).replaceAll("\\", "\\\\").replaceAll("'", "\\'");
    const jinjaAge = (template, expression) =>
      jinjaText(template).replace("{value}", `' ~ ${expression} ~ '`);

    const controlSwitch = (key, name, icon, columns = 6) => control(key) ? {
      type: "custom:bubble-card",
      card_type: "button",
      button_type: "switch",
      entity: control(key),
      name,
      icon,
      force_icon: true,
      show_state: true,
      card_layout: "large",
      grid_options: { columns },
    } : null;

    const controlButton = (key, name, icon, columns = "full") => control(key) ? {
      type: "button",
      entity: control(key),
      name,
      icon,
      show_state: false,
      grid_options: { columns },
    } : null;

    // Upstream battery_charging_rate is expressed in km/h, not kW. The
    // package-owned current_charge_power entity is the only power value that
    // may be rendered as kW.
    const currentChargePower = metric("current_charge_power");
    const canonicalMileage = metric("canonical_mileage");
    const remainingBatteryEnergy = metric("remaining_battery_energy_kwh");
    const remainingFuelLiters = metric("remaining_fuel_liters");
    const trailingElectricConsumption = metric("trailing_consumption_500km");
    const trailingFuelConsumption = metric("trailing_fuel_consumption_500km");
    const serviceBatteryEntity = entity("service_battery") || entity("service_battery_voltage");

    const bubble = (key, name, icon, subButton = [], columns = "full", entityOverride = null) => {
      const entityId = entityOverride || entity(key);
      return entityId ? {
        type: "custom:bubble-card",
        card_type: "button",
        button_type: "state",
        entity: entityId,
        name,
        icon,
        force_icon: true,
        show_state: true,
        card_layout: "large",
        button_action: { tap_action: { action: "more-info" } },
        sub_button: subButton.filter(Boolean),
        grid_options: { columns },
      } : null;
    };

    const lastTripResult = metric("last_trip_result");
    const nativeLastTrip = entity("last_trip");
    const lastTripDisplayEntity = lastTripResult || nativeLastTrip;
    const lastChargeResult = metric("last_charge_result");
    const nativeLastCharge = entity("last_charge");
    const lastChargeDisplayEntity = lastChargeResult || nativeLastCharge;

    const relativeEventStyles = `\${(() => {
      const e = hass.states[entity];
      const a = e?.attributes || {};
      const raw = a.end_time ?? a.window_end ?? a.stoppedAt ?? a.charge_end_time ?? e?.state;
      const timestamp = Date.parse(raw || '');
      let text = '—';
      if (Number.isFinite(timestamp)) {
        const minutes = Math.max(0, Math.floor((Date.now() - timestamp) / 60000));
        const fill = (template, value) => template.replace('{value}', String(value));
        text = minutes < 1
          ? ${literalText(strings.justNow)}
          : minutes < 60
            ? fill(${literalText(strings.minutesAgo)}, minutes)
            : minutes < 1440
              ? fill(${literalText(strings.hoursAgo)}, Math.floor(minutes / 60))
              : fill(${literalText(strings.daysAgo)}, Math.floor(minutes / 1440));
      }
      const target = card.querySelector('.bubble-state');
      if (target) target.innerText = text;
    })()}`;

    const press = (key, name, icon) => {
      const entityId = entity(key);
      return entityId ? {
        entity: entityId,
        name,
        icon,
        show_state: false,
        show_name: false,
        show_background: true,
        tap_action: {
          action: "perform-action",
          perform_action: "button.press",
          target: { entity_id: entityId },
        },
      } : null;
    };

    const subState = (key, name, icon) => {
      const entityId = entity(key);
      return entityId ? {
        entity: entityId,
        name,
        icon,
        show_state: true,
        show_name: false,
        show_background: true,
        tap_action: { action: "more-info" },
      } : null;
    };

    const separator = (name, icon) => ({
      type: "custom:bubble-card",
      card_type: "separator",
      name,
      icon,
      view_layout: { "grid-column": "1 / -1" },
    });

    const layoutCard = (cards) => ({
      type: "custom:layout-card",
      layout_type: "custom:grid-layout",
      layout: {
        "grid-template-columns": "repeat(2, minmax(0, 1fr))",
        "grid-auto-flow": "row",
        "grid-auto-rows": "auto",
        "grid-gap": "8px",
        margin: "0",
        padding: "0",
      },
      cards: present(cards).map((card) => {
        const { grid_options, ...layoutCompatibleCard } = card;
        const columns = grid_options?.columns;
        if (columns === "full" || Number(columns) >= 12) {
          return {
            ...layoutCompatibleCard,
            view_layout: {
              ...layoutCompatibleCard.view_layout,
              "grid-column": "1 / -1",
            },
          };
        }
        return layoutCompatibleCard;
      }),
    });

    const chargeSubStateFormatter = (index, entityId, kind = "text") => {
      if (!entityId) return "";
      const entityLiteral = JSON.stringify(entityId);
      const chargingEntityLiteral = JSON.stringify(entity("battery_charging"));
      const valueCode = kind === "power"
        ? `const chargingEntity = hass.states[${chargingEntityLiteral}];
        const charging = chargingEntity?.state === 'on';
        const value = stateEntity?.state;
        const numericValue = Number(value);
        const formatter = new Intl.NumberFormat(${literalText(localeFor(hass))}, { minimumFractionDigits: 1, maximumFractionDigits: 1 });\n        const text = !charging || invalid(value) || !Number.isFinite(numericValue) || numericValue <= 0 ? '-' : formatter.format(numericValue) + ' ' + (stateEntity.attributes?.unit_of_measurement || 'kW');`
        : kind === "time"
          ? `const value = stateEntity?.state;
        const raw = String(value ?? '').trim();
        const parsed = new Date(raw);
        const text = invalid(value) ? '-' : Number.isNaN(parsed.getTime()) ? (/^[0-9]{1,2}:[0-9]{2}$/.test(raw) ? raw.padStart(5, '0') : '-') : String(parsed.getHours()).padStart(2, '0') + ':' + String(parsed.getMinutes()).padStart(2, '0');`
          : `const text = invalid(stateEntity?.state) ? '-' : stateEntity.state;`;
      return "${(() => {\n" +
        `        const stateEntity = hass.states[${entityLiteral}];\n` +
        "        const invalid = (value) => !value || ['unknown', 'unavailable', 'none', 'NO'].includes(value);\n" +
        `        ${valueCode}\n` +
        `        const target = card.querySelector('.bubble-sub-button-${index} .bubble-sub-button-name-container');\n` +
        "        if (target) target.innerText = text;\n" +
        "      })()}";
    };

    const chargingCardSubStateStyles = [
      chargeSubStateFormatter(1, entity("battery_charging_type")),
      chargeSubStateFormatter(2, entity("battery_charging_end"), "time"),
      chargeSubStateFormatter(3, currentChargePower, "power"),
    ].filter(Boolean).join("\n");

    const chargingCard = entity("battery_charging") ? {
      type: "custom:bubble-card",
      card_type: "button",
      button_type: "state",
      entity: entity("battery_charging"),
      name: strings.chargeStatus,
      icon: "mdi:ev-station",
      show_state: true,
      force_icon: true,
      card_layout: "large",
      grid_options: { columns: 12, rows: 1.5 },
      button_action: { tap_action: { action: "more-info" } },
      sub_button: [
        subState("battery_charging_type", "AC/DC", "mdi:current-ac"),
        subState("battery_charging_end", strings.chargeEndShort, "mdi:clock-end"),
        currentChargePower ? { entity: currentChargePower, name: "kW", icon: "mdi:flash", show_state: true, show_name: false, show_background: true, tap_action: { action: "more-info" } } : null,
        subState("battery_plugged", strings.cable, "mdi:ev-plug-type2"),
      ].filter(Boolean),
      styles: `.bubble-button-card-container { position:relative !important; height:88px !important; min-height:88px !important; background:\${state === 'on' ? 'rgba(76,175,80,0.25)' : ''} !important; }
        .bubble-icon-container { position:absolute !important; left:8px !important; top:7px !important; }
        .bubble-icon { color:\${state === 'on' ? 'var(--success-color)' : ''} !important; }
        .bubble-name-container { position:absolute !important; top:7px !important; left:62px !important; right:10px !important; width:auto !important; overflow:visible !important; }
        .bubble-name,.bubble-state { white-space:nowrap !important; overflow:visible !important; text-overflow:unset !important; }
        .bubble-sub-button-container { position:absolute !important; left:8px !important; right:8px !important; bottom:6px !important; width:auto !important; margin:0 !important; padding:0 !important; display:flex !important; align-items:center !important; justify-content:flex-end !important; gap:6px !important; }
        .bubble-sub-button-4 { background-color:\${hass.states['${entity("battery_plugged")}']?.state === 'on' ? 'rgba(76,175,80,0.35)' : ''} !important; }
        .bubble-sub-button-4 > ha-icon { color:\${hass.states['${entity("battery_plugged")}']?.state === 'on' ? 'var(--success-color)' : ''} !important; }
        ${chargingCardSubStateStyles}
        \${(() => {
          const plug = hass.states[${literalText(entity("battery_plugged") || "")}];
          const charge = hass.states[${literalText(entity("battery_charging") || "")}];
          const history = hass.states[${literalText(serverChargeEntity || "")}]?.attributes;
          const result = hass.states[${literalText(lastChargeResult || "")}]?.attributes;
          const since = Date.parse(plug?.last_changed || "");
          const prior = [...(history?.charges || []), ...(result ? [result] : [])].some(row =>
            Number(row.energy_kwh) > 0 && Date.parse(row.start_time || "") >= since
            && Date.parse(row.end_time || "") >= since);
          const target = card.querySelector('.bubble-state');
          if (!target || !charge) return;
          if (plug?.state === 'on' && charge.state === 'off' && Number.isFinite(since) && prior) {
            target.innerText = ${literalText(strings.chargePaused)};
          } else if (target.innerText === ${literalText(strings.chargePaused)}) {
            target.innerText = typeof hass.formatEntityState === 'function' ? hass.formatEntityState(charge) : charge.state;
          }
        })()}`,
    } : null;

    const vehiclePicture = tracker ? hass.states[tracker]?.attributes?.entity_picture : undefined;
    const markerPicture = vehiclePicture
      ? `${vehiclePicture}${vehiclePicture.includes("?") ? "&" : "?"}v=3`
      : undefined;

    const vehicleInfoEntity = metric("vehicle_info");
    const vehicleInfoPopupCard = vehicleInfoEntity ? {
      type: "custom:bubble-card",
      card_type: "pop-up",
      hash: "#sv-vehicle-info",
      name: strings.vehicleMaintenanceData,
      icon: "mdi:car-info",
      popup_mode: "adaptive-dialog",
      popup_style: "classic",
      styles: `.bubble-pop-up { z-index:100 !important; } .bubble-pop-up-container { z-index:101 !important; }`,
      cards: [
        {
          type: "entities",
          title: strings.maintenance,
          show_header_toggle: false,
          entities: [
            { type: "attribute", entity: vehicleInfoEntity, attribute: "maintenance_days_remaining", name: strings.daysRemaining },
            { type: "attribute", entity: vehicleInfoEntity, attribute: "maintenance_mileage_remaining_km", name: strings.mileageRemaining },
            { type: "attribute", entity: vehicleInfoEntity, attribute: "maintenance_updated_at", name: strings.updated, time_format: "relative" },
          ],
        },
        {
          type: "entities",
          title: strings.vehicle,
          show_header_toggle: false,
          entities: [
            { type: "attribute", entity: vehicleInfoEntity, attribute: "brand", name: strings.brand },
            { type: "attribute", entity: vehicleInfoEntity, attribute: "vin", name: "VIN" },
          ],
        },
      ],
    } : null;

    /*
     * The generated LIVE view is capability driven. Dual-energy vehicles use
     * the native Battery + Fuel Hero, while EV/thermic-only vehicles retain the
     * compact universal overview card. The same cards remain independently
     * addable to any Home Assistant dashboard.
     */
    const hero = tracker && (entity("battery") || entity("fuel")) ? (supportsDualEnergy ? {
      type: "custom:sv-dashboard-dual-energy-overview-card",
      entry_id: attributes.entry_id,
      show_info: true,
      grid_options: { columns: "full", rows: 5 },
    } : {
      type: "custom:sv-dashboard-vehicle-overview-card",
      entry_id: attributes.entry_id,
      variant: "live",
      grid_options: { columns: "full", rows: 4.5 },
    }) : null;

    const overviewSections = [
      { type: "grid", cards: present([
        separator(strings.live, "mdi:car-connected"),
        hero,
        vehicleInfoPopupCard,
        entity("remote_commands") ? {
          ...bubble("remote_commands", strings.remote, "mdi:car-wireless", [press("wakeup", strings.manualWakeup, "mdi:car-connected")]),
          styles: `\${(() => { const e=hass.states[entity]; const raw=e?.state; const timestamp=Date.parse(e?.last_changed||''); const seconds=Number.isFinite(timestamp)?Math.max(0,Math.floor((Date.now()-timestamp)/1000)):null; const fill=(template,value)=>template.replace('{value}',String(value)); const age=seconds===null?${literalText(strings.ageUnknown)}:seconds<60?${literalText(strings.sinceJustNow)}:seconds<3600?fill(${literalText(strings.sinceMinutes)},Math.floor(seconds/60)):seconds<86400?fill(${literalText(strings.sinceHours)},Math.floor(seconds/3600)):fill(${literalText(strings.sinceDays)},Math.floor(seconds/86400)); const connection=raw==='on'?${literalText(strings.connected)}:raw==='off'?${literalText(strings.disconnected)}:${literalText(strings.unknown)}; card.querySelector('.bubble-state').innerText=connection+' · '+age; icon.setAttribute('icon',raw==='on'?'mdi:car-wireless':'mdi:car-wireless-off'); })()}`,
        } : null,
      ]) },
      { type: "grid", cards: present([
        separator(strings.consumptionUsage, "mdi:chart-line"),
        entity("mileage") ? { ...bubble("mileage", strings.mileage, "mdi:counter", [subState("engine", "", vehicleIcon)]), button_action: { tap_action: { action: "navigate", navigation_path: statisticsViewPath } }, styles: `.bubble-sub-button-1 { background-color:\${hass.states['${entity("engine")}']?.state === 'on' ? 'rgba(76,175,80,0.35)' : ''} !important; } .bubble-sub-button-1 > ha-icon { color:\${hass.states['${entity("engine")}']?.state === 'on' ? 'var(--success-color)' : ''} !important; }`, grid_options: { columns: "full" } } : null,
        supportsElectric && !supportsDualEnergy && trailingElectricConsumption ? { type: "custom:bubble-card", card_type: "button", button_type: "state", entity: trailingElectricConsumption, name: strings.trailingConsumption, icon: "mdi:lightning-bolt-circle", force_icon: true, card_layout: "large", button_action: { tap_action: { action: "navigate", navigation_path: statisticsViewPath } }, grid_options: { columns: 6 } } : null,
        supportsChargeHistory && metric("distance_since_charge") ? { type: "custom:bubble-card", card_type: "button", button_type: "state", entity: metric("distance_since_charge"), name: strings.distanceSinceCharge, icon: "mdi:map-marker-distance", force_icon: true, card_layout: "large", grid_options: { columns: 6 } } : null,
        supportsElectric && metric("current_trip_energy") ? { type: "custom:bubble-card", card_type: "button", button_type: "state", entity: metric("current_trip_energy"), name: strings.currentTripEnergy, icon: "mdi:battery-minus", force_icon: true, card_layout: "large" } : null,
        supportsFuel && !supportsDualEnergy ? bubble("fuel", strings.fuel, "mdi:gas-station", [], 6) : null,
        supportsFuel && !supportsDualEnergy ? bubble("fuel_autonomy", strings.fuelRange, "mdi:map-marker-distance", [], 6) : null,
        supportsFuel && !supportsDualEnergy ? bubble("fuel_consumption_instant", strings.fuelConsumption, "mdi:gas-station-outline") : null,
      ]) },
      supportsDualEnergy && (remainingBatteryEnergy || remainingFuelLiters || trailingElectricConsumption || trailingFuelConsumption) ? { type: "grid", cards: present([
        separator(strings.consumptionReserves, "mdi:gauge"),
        remainingBatteryEnergy ? bubble("remaining_battery_energy_kwh", strings.remainingBatteryEnergy, "mdi:battery-medium", [], 6, remainingBatteryEnergy) : null,
        trailingElectricConsumption ? bubble("trailing_consumption_500km", strings.trailingElectricConsumption, "mdi:lightning-bolt-circle", [], 6, trailingElectricConsumption) : null,
        remainingFuelLiters ? bubble("remaining_fuel_liters", strings.remainingFuel, "mdi:gas-station", [], 6, remainingFuelLiters) : null,
        trailingFuelConsumption ? bubble("trailing_fuel_consumption_500km", strings.trailingFuelConsumption, "mdi:chart-line", [], 6, trailingFuelConsumption) : null,
      ]) } : { type: "grid", cards: [] },
      { type: "grid", cards: present([
        separator(strings.quickActions, "mdi:lightning-bolt"),
        bubble("command_status", strings.commandStatus, "mdi:remote"),
        entity("preconditioning") ? {
          ...bubble("preconditioning", strings.climate, "mdi:air-conditioner", [press("preconditioning_start", strings.startClimate, "mdi:fan"), press("preconditioning_stop", strings.stopClimate, "mdi:fan-off")]),
          styles: `@keyframes svClimateQuickPending {0%,100%{opacity:.4}50%{opacity:1}} @media (prefers-reduced-motion:reduce){.bubble-icon{animation:none !important}} \${(() => {
            const value = hass.states[entity];
            const view = (${climatePresentation.toString()})(value, hass.states[${literalText(entity("temperature") || "")}], Date.now(), hass.states[${literalText(entity("preconditioning_start") || "")}], hass.states[${literalText(entity("preconditioning_stop") || "")}]);
            const target = card.querySelector('.bubble-state');
            if (target) target.innerText = view.pending ? ${literalText(strings.climatePending)} : typeof hass.formatEntityState === 'function' && value ? hass.formatEntityState({...value,state:view.active?'on':'off'}) : view.active ? ${literalText(strings.departureActive)} : ${literalText(strings.departureInactive)};
            if (icon) {
              icon.setAttribute('icon', view.icon);
              icon.style.setProperty('color', view.color || (view.active?'var(--success-color)':'var(--secondary-text-color)'), 'important');
              icon.style.setProperty('animation', view.pending?'svClimateQuickPending 1.2s ease-in-out infinite':'none', 'important');
            }
          })()}`
        } : null,
      ]) },
      { type: "grid", cards: present([
        supportsCharging ? separator(strings.chargingRange, "mdi:battery-charging") : null,
        supportsCharging ? chargingCard : null,
        ...chargeLimitCards(mapped, strings, supportsCharging),
        nativeChargeLimitCard(mapped, strings, supportsCharging, hass.states),
        supportsCharging ? bubble("battery_charging_start", strings.chargeStart, "mdi:clock-start", [], 6) : null,
        supportsCharging && entity("battery_charging") ? { type: "conditional", conditions: [{ condition: "state", entity: entity("battery_charging"), state: "on" }], card: { type: "custom:sv-dashboard-charge-curve-browser-card", title: strings.chargeCurve, charging_entity: entity("battery_charging"), soc_entity: entity("battery"), power_entity: currentChargePower, mode_entity: entity("battery_charging_type"), capacity_entity: entity("battery_capacity"), server_entity: serverChargeEntity, include_active: true, hours_to_show: historyHours, fallback_capacity_kwh: null }, grid_options: { columns: "full" } } : null,
      ]) },
      { type: "grid", cards: present([
        separator(strings.position, "mdi:map-marker"),
        tracker ? { type: "custom:map-card", focus_entity: tracker, zoom: 17, theme_mode: "auto", entities: [{ entity: tracker, display: "marker", label: " ", picture: markerPicture, size: 90, color: "transparent", css: "--sv-transparent-picture-marker: 1; --ha-marker-color: transparent; --card-background-color: transparent; --ha-marker-border-radius: 0px; border: 0 !important; border-radius: 0 !important; box-shadow: none !important; filter: none !important; -webkit-filter: none !important;" }], map_options: { zoomControl: true }, grid_options: { columns: "full", rows: 5 } } : markdown(`**${strings.trackerUnavailable}**`),
      ]) },
      { type: "grid", cards: present([
        supportsElectric ? separator(strings.batteryHealth, "mdi:battery-heart-variant") : serviceBatteryEntity ? separator(strings.serviceBattery, "mdi:car-battery") : null,
        supportsElectric && entity("battery_health_capacity") ? { ...bubble("battery_health_capacity", strings.batteryHealthCapacity, "mdi:battery-heart", [], 6), button_action: { tap_action: { action: "navigate", navigation_path: statisticsViewPath } } } : null,
        supportsElectric && entity("battery_health_resistance") ? { ...bubble("battery_health_resistance", strings.batteryHealthResistance, "mdi:resistor", [], 6), button_action: { tap_action: { action: "navigate", navigation_path: statisticsViewPath } } } : null,
        supportsElectric ? bubble("battery_capacity", strings.highVoltageBattery, "mdi:car-battery", [], 6) : null,
        serviceBatteryEntity ? bubble("service_battery", strings.serviceBattery, "mdi:car-battery", [], 6, serviceBatteryEntity) : null,
      ]) },
      { type: "grid", cards: present([
        separator(strings.latestActivities, "mdi:history"),
        lastTripDisplayEntity ? bubble("last_trip", strings.lastTrip, "mdi:map-marker-distance", [], 6, lastTripDisplayEntity) : null,
        supportsCharging && lastChargeDisplayEntity ? { ...bubble("last_charge", strings.lastCharge, "mdi:ev-station", [], 6, lastChargeDisplayEntity), styles: relativeEventStyles } : null,
        modules.trips && lastTripDisplayEntity ? { type: "custom:sv-dashboard-trip-history-card", entity: lastTripDisplayEntity, server_entity: serverTripEntity, trip_entities: [nativeLastTrip].filter(Boolean), energy_entities: supportsElectric ? [lastTripResult].filter(Boolean) : [], title: strings.tripHistory, language: language(hass), hybrid_layout: supportsDualEnergy, compact_filters: true, history_browser: true, filter_days: 0, hide_short_trips: true, show_zero_events: false, hours_to_show: historyHours, max_trips: 0, grid_options: { columns: "full" } } : null,
        modules.trips && supportsFuel ? { type: "custom:sv-dashboard-fuel-history-card", entry_id: attributes.entry_id, fuel_entity: entity("fuel"), hours_to_show: historyHours, max_events: 50, grid_options: { columns: "full" } } : null,
        modules.charging && supportsChargeHistory ? { type: "custom:sv-dashboard-charge-history-card", title: strings.chargeHistory, server_entity: serverChargeEntity, language: language(hass), charging_entity: entity("battery_charging"), soc_entity: entity("battery"), power_entity: currentChargePower, mode_entity: entity("battery_charging_type"), capacity_entity: entity("battery_capacity"), result_entity: lastChargeResult, mileage_entity: entity("mileage"), navigation_path: chargeViewPath, selection_storage_key: chargeSelectionKey, history_browser: true, hours_to_show: historyHours, max_sessions: 50, fallback_capacity_kwh: null, grid_options: { columns: "full" } } : null,
      ]) },
    ].filter((section) => section.cards.length);

    const views = [{
      title: strings.vehicle,
      path: "vehicle",
      icon: vehicleIcon,
      type: "custom:horizontal-layout",
      layout: {
        width: 300,
        max_width: 480,
        max_cols: 2,
        margin: "0px 8px 0px 8px",
        padding: "4px 0px 4px 0px",
        card_margin: "4px 8px 8px",
      },
      cards: overviewSections.map((section) => layoutCard(section.cards)),
    }];

    if (entity("battery_health_capacity") || entity("battery_health_resistance") || canonicalMileage || entity("mileage") || trailingElectricConsumption || trailingFuelConsumption || (supportsElectric && !supportsDualEnergy && serverTripEntity)) {
      const statisticsCards = [
        supportsElectric && entity("battery_health_capacity") ? { type: "statistics-graph", title: strings.sohCapacityHistory, entities: [entity("battery_health_capacity")], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "week", stat_types: ["mean", "min", "max"], chart_type: "line", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
        supportsElectric && entity("battery_health_resistance") ? { type: "statistics-graph", title: strings.sohResistanceHistory, entities: [entity("battery_health_resistance")], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "week", stat_types: ["mean", "min", "max"], chart_type: "line", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
        (canonicalMileage || entity("mileage")) ? { type: "statistics-graph", title: strings.mileageHistory, entities: [canonicalMileage || entity("mileage")], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "week", stat_types: ["state"], chart_type: "line", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
        canonicalMileage ? { type: "statistics-graph", title: strings.drivenDistanceHistory, entities: [canonicalMileage], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "month", stat_types: ["change"], chart_type: "bar", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
        supportsElectric && trailingElectricConsumption ? { type: "statistics-graph", title: strings.consumptionHistory, entities: [trailingElectricConsumption], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "week", stat_types: ["mean"], chart_type: "line", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
        supportsElectric && !supportsDualEnergy && serverTripEntity ? { type: "custom:sv-dashboard-monthly-statistics-card", entity: serverTripEntity, grid_options: { columns: "full" } } : null,
        supportsElectric && !supportsDualEnergy && serverTripEntity ? { type: "custom:sv-dashboard-range-calculator-card", entity: serverTripEntity, soc_entity: entity("battery"), soh_entity: entity("battery_health_capacity"), capacity_entity: entity("battery_capacity"), temperature_entity: entity("temperature"), range_entity: entity("autonomy"), grid_options: { columns: "full" } } : null,
        supportsFuel && trailingFuelConsumption ? { type: "statistics-graph", title: strings.trailingFuelConsumption, entities: [trailingFuelConsumption], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "week", stat_types: ["mean"], chart_type: "line", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
        supportsFuel && entity("fuel_consumption_instant") ? { type: "statistics-graph", title: strings.fuelConsumption, entities: [entity("fuel_consumption_instant")], days_to_show: LONG_TERM_STATISTICS_DAYS, period: "week", stat_types: ["mean"], chart_type: "line", hide_legend: true, grid_options: { columns: "full", rows: 5 } } : null,
      ];
      const historyCards = statisticsCards.slice(0, 4).filter(Boolean);
      const consumptionCards = statisticsCards.slice(4).filter(Boolean);
      views.push({ title: strings.longTermStatistics, path: "statistics", icon: "mdi:chart-timeline-variant", type: "sections", max_columns: 2, sections: [
        { type: "grid", cards: [{ type: "heading", heading: strings.longTermStatistics, icon: "mdi:chart-timeline-variant", heading_style: "title" }, markdown(strings.longTermStatisticsIntro), ...historyCards] },
        ...(consumptionCards.length ? [{ type: "grid", cards: consumptionCards }] : []),
      ] });
    }

    if (modules.trips && serverTripEntity) {
      views.push({
        title: strings.tripHistory,
        path: "trips",
        icon: "mdi:routes",
        type: "sections",
        max_columns: 2,
        sections: [{
          type: "grid",
          cards: [
            { type: "heading", heading: strings.tripHistory, icon: "mdi:car-clock", heading_style: "title" },
            markdown(strings.tripHistoryIntro),
            control("sync_server_history") ? controlButton("sync_server_history", strings.syncServerHistory, "mdi:database-sync") : null,
            { type: "custom:sv-dashboard-trip-history-card", entity: lastTripDisplayEntity, server_entity: serverTripEntity, trip_entities: [nativeLastTrip].filter(Boolean), energy_entities: supportsElectric ? [lastTripResult].filter(Boolean) : [], title: strings.tripHistory, language: language(hass), hybrid_layout: supportsDualEnergy, hours_to_show: historyHours, expanded_window: true, initial_visible_trips: 100, max_trips: 0, grid_options: { columns: "full", rows: 10 } },
            supportsFuel ? { type: "custom:sv-dashboard-fuel-history-card", entry_id: attributes.entry_id, fuel_entity: entity("fuel"), hours_to_show: historyHours, max_events: 100, grid_options: { columns: "full", rows: 5 } } : null,
          ].filter(Boolean),
        }],
      });
    }

    if (modules.charging && supportsChargeHistory) {
      views.push({
        title: strings.chargeCurves,
        path: "charging",
        icon: "mdi:battery-charging",
        type: "sections",
        max_columns: 2,
        sections: [
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.historicalChargeCurves, icon: "mdi:chart-line" },
              markdown(strings.chargeCurvesIntro.replace("{days}", Math.round(historyHours / 24))),
              {
                type: "custom:sv-dashboard-charge-curve-browser-card",
                compare_dc: !supportsDualEnergy,
                title: strings.selectChargeCurve,
                charging_entity: entity("battery_charging"),
                soc_entity: entity("battery"),
                power_entity: currentChargePower,
                mode_entity: entity("battery_charging_type"),
                capacity_entity: entity("battery_capacity"),
                result_entity: lastChargeResult,
                server_entity: serverChargeEntity,
                navigation_path: chargeViewPath,
                selection_storage_key: chargeSelectionKey,
                hours_to_show: historyHours,
                fallback_capacity_kwh: null,
                grid_options: { columns: "full", rows: 6 },
              },
            ],
          },
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.interpretation, heading_style: "subtitle", icon: "mdi:information-outline" },
              markdown(strings.chargeCurvesNotes),
            ],
          },
        ],
      });
    }

    if (modules.gps && tracker) {
      const gpsPositionDetails = `{% set tracker = '${tracker}' %}\n{% set lat = state_attr(tracker, 'latitude') %}\n{% set lon = state_attr(tracker, 'longitude') %}\n{% set updated = states[tracker].last_updated %}\n{% set age = (as_timestamp(now()) - as_timestamp(updated)) | int(0) %}\n{% if age < 60 %}{% set age_text = '${jinjaText(strings.justNow)}' %}{% elif age < 3600 %}{% set age_text = '${jinjaAge(strings.minutesAgo, "((age / 60) | int)")}' %}{% elif age < 86400 %}{% set age_text = '${jinjaAge(strings.hoursAgo, "((age / 3600) | int)")}' %}{% else %}{% set age_text = '${jinjaAge(strings.daysAgo, "((age / 86400) | int)")}' %}{% endif %}\n### 📍 ${strings.coordinates}\n{% if lat is not none and lon is not none %}\n**${strings.latitude}:** {{ lat | round(6) }}  \n**${strings.longitude}:** {{ lon | round(6) }}\n**${strings.positionUpdate}:** {{ age_text }}\n{% else %}\n${strings.noGpsCoordinates}\n{% endif %}`;

      const gpsBaseMap = {
        type: "custom:map-card",
        focus_entity: tracker,
        zoom: 11,
        theme_mode: "auto",
        entities: [
          {
            entity: tracker,
            display: "marker",
            label: " ",
            picture: markerPicture,
            size: 72,
            color: "transparent",
            css: "--sv-transparent-picture-marker: 1; --ha-marker-color: transparent; --card-background-color: transparent; --ha-marker-border-radius: 0px; border: none !important; box-shadow: none !important; filter: none !important; -webkit-filter: none !important;",
            history_line_color: "#03a9f4",
            history_show_dots: true,
            history_show_lines: true,
            gradual_opacity: 0.45,
            use_base_entity_only: true,
            position_update_threshold: 0,
          },
          ...(serverGpsEntity ? [{
            entity: serverGpsEntity,
            display: "state",
            geojson: { attribute: "geojson", color: "#ff9800", weight: 3, opacity: 0.8, hide_marker: true },
            focus_on_fit: false,
            tap_action: { action: "more-info" },
          }, {
            entity: serverGpsEntity, display: "state",
            geojson: { attribute: "archive_geojson", color: "#03a9f4", weight: 3, opacity: 0.7, hide_marker: true },
            focus_on_fit: false,
            tap_action: { action: "more-info" },
          }] : []),
        ],
        map_options: { zoomControl: true },
      };

      views.push({
        title: strings.gps,
        path: "gps",
        icon: "mdi:map-marker-outline",
        type: "sections",
        max_columns: 2,
        sections: [
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.gps, icon: "mdi:map-marker-path" },
              { type: "custom:sv-dashboard-gps-date-card", storage_key: gpsDateStorageKey },
              markdown(strings.gpsIntro),
              { type: "entities", title: strings.currentVehiclePosition, show_header_toggle: false, entities: [{ entity: tracker, name: strings.vehicle }] },
              { type: "markdown", content: gpsPositionDetails, entity_id: [tracker] },
            ],
          },
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.position, icon: "mdi:map-marker-path", heading_style: "title" },
              {
                type: "custom:sv-dashboard-gps-map-card",
                storage_key: gpsDateStorageKey,
                server_entity: serverGpsEntity,
                tracker_entity: tracker,
                base_config: gpsBaseMap,
                grid_options: { columns: "full", rows: 8 },
              },
            ],
          },
        ],
      });
    }

    if (modules.wakeup) {
      const wakeupStatusEntity = entity("command_status") || control("manual_wakeup");
      const wakeupIntervalEntity = control("notification_setting_wakeup_interval_minutes");
      const staleHomeEntity = control("notification_setting_stale_home_hours");
      const staleAwayEntity = control("notification_setting_stale_away_hours");
      const probeWaitEntity = control("notification_setting_probe_wait_minutes");
      const wakeupActivity = `### ${strings.wakeupActivity24h}

{% set d = state_attr('${statusEntity}', 'notification_diagnostics') or {} %}
**${strings.wakeupsToday}:** {{ d.get('wakeup_count_today', 0) }}  
**${strings.lastWakeup}:** {{ relative_time(as_datetime(d.get('last_wakeup'))) if d.get('last_wakeup') else '—' }}  
**${strings.homeZones}:** {{ (d.get('home_zones') or []) | join(', ') }}

{% set activity = d.get('wakeup_activity') or [] %}
{% if activity %}
{% for item in (activity[-8:] | reverse) %}
- {{ relative_time(as_datetime(item.get('time'))) if item.get('time') else '—' }} · {{ item.get('message') or '—' }}
{% endfor %}
{% else %}
—
{% endif %}`;
      const reachabilityDiagnostics = `### ${strings.reachability}

{% set d = state_attr('${statusEntity}', 'notification_diagnostics') or {} %}
{% set source = d.get('heartbeat_source') %}
**${strings.lastVehicleData}:** {{ relative_time(as_datetime(d.get('heartbeat'))) if d.get('heartbeat') else '—' }}  
**${strings.heartbeatSource}:** {{ '${strings.heartbeatSourceUpstream}' if source in ['upstream_payload_timestamp', 'source_attribute'] else '${strings.heartbeatSourceHa}' if source == 'ha_last_updated' else source or '—' }}  
**${strings.outageStatus}:** {{ '${strings.outageActive}' if d.get('outage_since') else '—' }}  
**${strings.outageSince}:** {{ relative_time(as_datetime(d.get('outage_since'))) if d.get('outage_since') else '—' }}  
**${strings.lastProbe}:** {{ relative_time(as_datetime(d.get('probe_at'))) if d.get('probe_at') else '—' }}`;
      const wakeupSettings = [
        wakeupIntervalEntity ? { entity: wakeupIntervalEntity, name: strings.wakeupInterval, icon: "mdi:timer-sync-outline" } : null,
        staleHomeEntity ? { entity: staleHomeEntity, name: strings.staleAtHome, icon: "mdi:home-clock-outline" } : null,
        staleAwayEntity ? { entity: staleAwayEntity, name: strings.staleAway, icon: "mdi:car-clock" } : null,
        probeWaitEntity ? { entity: probeWaitEntity, name: strings.probeWait, icon: "mdi:timer-sand" } : null,
      ].filter(Boolean);
      views.push({
        title: strings.wakeup,
        path: "wakeup",
        icon: "mdi:remote",
        type: "sections",
        max_columns: 3,
        sections: [
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.wakeup, icon: "mdi:power-sleep", heading_style: "title" },
              control("manual_wakeup") ? {
                type: "custom:bubble-card",
                card_type: "button",
                button_type: "state",
                entity: wakeupStatusEntity,
                name: strings.manualWakeup,
                icon: "mdi:car-key",
                show_state: Boolean(entity("command_status")),
                force_icon: true,
                card_layout: "large",
                button_action: {
                  tap_action: {
                    action: "perform-action",
                    perform_action: "button.press",
                    target: { entity_id: control("manual_wakeup") },
                  },
                },
                grid_options: { columns: "full" },
              } : entity("wakeup") ? { type: "button", entity: entity("wakeup"), name: strings.manualWakeup, icon: "mdi:car-key", show_state: false, grid_options: { columns: "full" } } : null,
              controlSwitch("wakeup_hourly", strings.periodicWakeup, "mdi:car-clock", "full"),
              controlSwitch("wakeup_probe", strings.availabilityProbe, "mdi:access-point-check", "full"),
              supportsCharging ? controlSwitch("wakeup_charging", strings.chargeWakeup, "mdi:battery-sync-outline", "full") : null,
              wakeupSettings.length ? { type: "entities", entities: wakeupSettings, show_header_toggle: false, grid_options: { columns: "full" } } : null,
              bubble("remote_commands", strings.remote, "mdi:car-wireless"),
            ].filter(Boolean),
          },
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.wakeupActivity24h, icon: "mdi:history", heading_style: "title" },
              { type: "markdown", content: wakeupActivity, entity_id: [statusEntity], grid_options: { columns: "full" } },
            ],
          },
          {
            type: "grid",
            cards: [
              { type: "heading", heading: strings.reachability, icon: "mdi:access-point-network", heading_style: "title" },
              ...remoteAccessCards(statusEntity, strings),
              { type: "markdown", content: reachabilityDiagnostics, entity_id: [statusEntity], grid_options: { columns: "full" } },
            ],
          },
        ],
      });
    }

    if (modules.notifications) {
      const recipientControls = Object.entries(controls)
        .filter(([key]) => key.startsWith("recipient_"))
        .map(([key, entityId]) => ({ key, entityId }));
      const notificationSetting = (key) => control(`notification_setting_${key}`);
      const notificationSettingsCard = (title, entries) => {
        const entities = entries
          .map(([key, name, icon]) => {
            const entityId = notificationSetting(key);
            return entityId ? { entity: entityId, name, icon } : null;
          })
          .filter(Boolean);
        return entities.length ? {
          type: "entities",
          title,
          entities,
          show_header_toggle: false,
          grid_options: { columns: "full" },
        } : null;
      };
      const warningThresholds = notificationSettingsCard(strings.notificationWarningThresholds, [
        supportsElectric ? ["range_warning_km", strings.rangeWarning, "mdi:map-marker-distance"] : null,
        supportsElectric ? ["range_reset_km", strings.rangeReset, "mdi:map-marker-check"] : null,
        supportsElectric ? ["home_soc_warning", strings.homeSocWarning, "mdi:battery-alert"] : null,
        supportsElectric ? ["home_soc_reset", strings.homeSocReset, "mdi:battery-check"] : null,
        ["service_battery_warning", strings.battery12Warning, "mdi:car-battery"],
        ["service_battery_reset", strings.battery12Reset, "mdi:car-battery"],
      ].filter(Boolean));
      const timingAvailability = notificationSettingsCard(strings.notificationTimingAvailability, [
        supportsElectric ? ["home_delay_minutes", strings.homeWarningDelay, "mdi:timer-outline"] : null,
        ["stale_home_hours", strings.staleAtHome, "mdi:home-clock-outline"],
        ["stale_away_hours", strings.staleAway, "mdi:car-clock"],
        ["probe_wait_minutes", strings.probeWait, "mdi:timer-sand"],
        supportsCharging ? ["charge_start_delay_minutes", strings.chargeStartDelay, "mdi:timer-play-outline"] : null,
      ].filter(Boolean));
      const quietHours = notificationSettingsCard(strings.notificationQuietHours, [
        ["quiet_start", strings.quietStart, "mdi:weather-night"],
        ["quiet_end", strings.quietEnd, "mdi:weather-sunny"],
      ]);
      const notificationDiagnostics = `### ${strings.notificationDiagnostics}

{% set d = state_attr('${statusEntity}', 'notification_diagnostics') or {} %}
{% set last = d.get('last_notification') or {} %}
{% set heartbeat_source = d.get('heartbeat_source') %}
**${strings.lastNotificationType}:** {{ last.get('type') or '—' }}<br>
**${strings.lastNotificationTime}:** {{ last.get('time') or '—' }}<br>
**${strings.lastNotificationMessage}:** {{ last.get('message') or '—' }}

**${strings.heartbeatSource}:** {{ '${strings.heartbeatSourceUpstream}' if heartbeat_source in ['upstream_payload_timestamp', 'source_attribute'] else '${strings.heartbeatSourceHa}' if heartbeat_source == 'ha_last_updated' else heartbeat_source or '—' }}<br>
**${strings.heartbeatTime}:** {{ d.get('heartbeat') or '—' }}<br>
**${strings.outageStatus}:** {{ '${strings.outageActive}' if d.get('outage_since') else '—' }}<br>
**${strings.outageSince}:** {{ d.get('outage_since') or '—' }}<br>
**${strings.probeStatus}:** {{ '${strings.probePending}' if d.get('probe_at') else '—' }}<br>
**${strings.probeTime}:** {{ d.get('probe_at') or '—' }}`;
      views.push({
        title: strings.notifications,
        path: "notifications",
        icon: "mdi:bell-outline",
        type: "sections",
        max_columns: 2,
        sections: [{
          type: "grid",
          cards: present([
            { type: "heading", heading: strings.notifications, icon: "mdi:bell-check-outline", heading_style: "title" },
            controlSwitch("notifications", strings.notifications, "mdi:bell-ring-outline", "full"),
            controlSwitch("alerts", strings.vehicleAlerts, "mdi:alert-outline", "full"),
            controlSwitch("trip_reports", strings.tripReports, "mdi:car-info", "full"),
            supportsCharging ? controlSwitch("charge_reports", strings.chargeReports, "mdi:ev-station", "full") : null,
            { type: "heading", heading: strings.notificationRecipients, icon: "mdi:send-outline", heading_style: "subtitle" },
            { ...markdown(strings.recipientsHint), grid_options: { columns: "full" } },
            recipientControls.length ? recipientControls.map(({ key, entityId }) => ({ type: "custom:bubble-card", card_type: "button", button_type: "switch", entity: entityId, name: key.replace(/^recipient_/, "").replace(/^notify_/, "").replace(/^mobile_app_/, "").replaceAll("_", " "), icon: "mdi:account-bell-outline", force_icon: true, show_state: true, card_layout: "large", grid_options: { columns: "full" } })) : markdown(strings.noRecipients),
            { type: "button", name: strings.manageRecipients, icon: "mdi:account-multiple-plus-outline", show_state: false, tap_action: { action: "navigate", navigation_path: `/config/integrations/integration/${STATUS_DOMAIN}` }, grid_options: { columns: "full" } },
            controlButton("test_notification", strings.testNotification, "mdi:message-alert-outline"),
            { type: "heading", heading: strings.notificationSettings, icon: "mdi:tune-variant", heading_style: "subtitle" },
            warningThresholds || markdown(strings.notificationSettingsUnavailable),
            timingAvailability,
            quietHours,
            controlButton("reset_notification_defaults", strings.restoreNotificationDefaults, "mdi:restore"),
            { type: "markdown", content: notificationDiagnostics, entity_id: [statusEntity], grid_options: { columns: "full" } },
          ].flat()),
        }],
      });
    }

    if (entity("preconditioning_start") || entity("preconditioning_start_button")) {
      views.push({
        title: strings.departureTitle, path: "departure", icon: "mdi:calendar-clock", type: "sections", max_columns: 2,
        sections: [{type:"grid",column_span:2,cards:[{type:"custom:sv-dashboard-departure-planning-card",entry_id:attributes.entry_id,grid_options:{columns:"full"}}]}],
      });
    }

    views.push({
      title: strings.help,
      path: "help",
      icon: "mdi:help-circle-outline",
      type: "sections",
      max_columns: 1,
      sections: [{ type: "grid", cards: [{ type: "heading", heading: strings.help, icon: "mdi:help-circle-outline", heading_style: "title" }, markdown(`**SV Dashboard · ${attributes.installed_version || "—"}**`), markdown(strings.helpContent), ...(supportsElectric && !supportsDualEnergy ? [markdown("## "+strings.rangeCalcLowTitle+"\n\n"+strings.rangeCalcLowGeneral), markdown("### "+strings.rangeCalcLowC3Title+"\n\n"+strings.rangeCalcLowC3+"\n\n[PDF](https://service.citroen.com/ACddb/modeles/c3.cc2eu/eGuide_cc21eu_ed01-24/pdfs/9999_9999_530_de-DE.pdf) · [ADAC Autotest (PDF, 14)](https://www.adac.de/rund-ums-fahrzeug/autokatalog/marken-modelle/citroen/c3/4generation/330136/)")] : [])] }],
    });

    views.push({
      title: strings.system,
      path: "system",
      icon: "mdi:cog-outline",
      type: "sections",
      max_columns: 2,
      sections: [{ type: "grid", cards: present([
        { type: "heading", heading: strings.system, icon: "mdi:car-cog", heading_style: "title" },
        bubble(null, strings.status, "mdi:car-cog", [], "full", statusEntity),
        { type: "custom:bubble-card", card_type: "button", button_type: "state", entity: statusEntity, name: strings.mappedEntities, icon: "mdi:transit-connection-variant", show_state: true, force_icon: true, card_layout: "large", grid_options: { columns: "full" }, styles: `\${(() => { const target=card.querySelector('.bubble-state'); if (target) target.innerText='${mappedEntityCount}'; })()}` },
        { type: "custom:sv-dashboard-vehicle-diagnostics-card", entry_id: attributes.entry_id, grid_options: { columns: "full" } },
        { type: "custom:sv-dashboard-vehicle-audit-card", entry_id: attributes.entry_id, grid_options: { columns: "full" } },
        entity("privacy") ? separator(strings.privacySharing, "mdi:shield-account") : null,
        entity("privacy") ? { ...bubble("privacy", strings.privacyDataSharing, "mdi:shield-check", [subState("privacy_mode", "", "mdi:shield-account")]), show_state: false, styles: `\${(() => { const raw=hass.states[entity]?.state; card.querySelector('.bubble-state').innerText=raw==='on'?${literalText(strings.unrestricted)}:raw==='off'?${literalText(strings.restricted)}:'—'; icon.setAttribute('icon',raw==='on'?'mdi:shield-check':raw==='off'?'mdi:shield-alert-outline':'mdi:shield-question'); })()}` } : null,
        separator(strings.settings, "mdi:cog-outline"),
        markdown(strings.remoteAccessInfo),
        stellantisIntegrationLink(strings),
        refreshIntervalPreset ? { type: "custom:bubble-card", card_type: "select", entity: refreshIntervalPreset, name: strings.refreshInterval, icon: "mdi:update", show_state: true, force_icon: true } : entity("refresh_interval") ? { type: "custom:bubble-card", card_type: "button", button_type: "state", entity: entity("refresh_interval"), name: strings.refreshInterval, icon: "mdi:update", show_state: true, force_icon: true, button_action: { tap_action: { action: "more-info" }, hold_action: { action: "more-info" } } } : null,
        supportsElectric && entity("battery_values_correction") ? { type: "custom:bubble-card", card_type: "button", button_type: "switch", entity: entity("battery_values_correction"), name: strings.correctBatteryValues, icon: "mdi:auto-fix", show_state: true, force_icon: true } : null,
        entity("abrp_sync") ? separator("ABRP", "mdi:map-marker-path") : null,
        entity("abrp_sync") ? { type: "custom:bubble-card", card_type: "button", button_type: "switch", entity: entity("abrp_sync"), name: strings.abrpLiveData, icon: "mdi:transit-connection-variant", show_state: true, force_icon: true } : null,
        entity("abrp_token") ? { type: "custom:bubble-card", card_type: "button", button_type: "state", entity: entity("abrp_token"), name: "ABRP Token", icon: "mdi:key", show_state: false, force_icon: true, button_action: { tap_action: { action: "more-info" } } } : null,
      ]) }],
    });

    // Home Assistant renders this array left-to-right. Keep Vehicle on the
    // left and Help on the far right, matching the requested right-to-left
    // reading order: Help → System → Notifications → … → Vehicle.
    const viewOrder = ["vehicle", "departure", "trips", "charging", "statistics", "gps", "wakeup", "notifications", "system", "help"];
    views.sort((left, right) => viewOrder.indexOf(left.path) - viewOrder.indexOf(right.path));
    return { title: strings.name, icon: vehicleIcon, views };
  }
}

class SvDashboardStrategyEditor extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._render();
    queueMicrotask(() => this.configChanged(this._config));
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  connectedCallback() {
    this._render();
  }

  _render() {
    if (!this.isConnected && !this._hass) return;
    const context = this._hass || { locale: { language: typeof navigator !== "undefined" ? navigator.language : "en" } };
    const strings = t(context);
    this.innerHTML = `
      <div style="padding: 8px 0; line-height: 1.5;">
        <strong>${strings.name}</strong><br>
        ${strings.strategyEditorDescription}
      </div>`;
  }

  configChanged(config) {
    this.dispatchEvent(new CustomEvent("config-changed", {
      bubbles: true,
      composed: true,
      detail: { config },
    }));
  }
}

if (!customElements.get("ll-strategy-dashboard-sv-dashboard")) {
  customElements.define("ll-strategy-dashboard-sv-dashboard", SvDashboardStrategy);
}
if (!customElements.get("sv-dashboard-strategy-editor")) {
  customElements.define("sv-dashboard-strategy-editor", SvDashboardStrategyEditor);
}

const strategyRegistrationStrings = t({
  locale: { language: typeof navigator !== "undefined" ? navigator.language : "en" },
});
window.customStrategies = window.customStrategies || [];
if (!window.customStrategies.some((strategy) => strategy.type === STRATEGY_TYPE)) {
  window.customStrategies.push({
    type: STRATEGY_TYPE,
    strategyType: "dashboard",
    name: strategyRegistrationStrings.name,
    description: strategyRegistrationStrings.description,
  });
}
