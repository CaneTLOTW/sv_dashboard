# Installation

## Prerequisites

SV Dashboard is distributed as a community **Integration** repository through the built-in Home Assistant Marketplace (2026.11+) or legacy HACS (2026.5–2026.10).

Required Home Assistant baseline: **2026.5.0 or later**.

Install and configure these projects first through Marketplace or legacy HACS. Install Stellantis Vehicles as an Integration; install the other four as Dashboard cards/plugins (legacy HACS: Dashboard/Frontend). Follow each project's own custom repository instructions if it is not listed.

1. [Stellantis Vehicles](https://github.com/andreadegiovine/homeassistant-stellantis-vehicles)
2. [Bubble Card](https://github.com/Clooos/Bubble-Card)
3. [Button Card](https://github.com/custom-cards/button-card)
4. [ha-map-card](https://github.com/nathan-gs/ha-map-card)
5. [layout-card](https://github.com/thomasloven/lovelace-layout-card)

Stellantis Vehicles must already be authenticated and expose a real Home Assistant vehicle device. Mileage and tracker data form the universal baseline. Battery entities are only required for battery-specific features.

The four frontend dependencies must also be loaded as Lovelace JavaScript modules.

## Install through Marketplace (Home Assistant 2026.11+)

[![Open SV Dashboard in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=CaneTLOTW&repository=sv_dashboard&category=integration)

1. Open **Settings → Marketplace**.
2. Search for SV Dashboard. If it is not in the catalog, connect GitHub when requested and add `https://github.com/CaneTLOTW/sv_dashboard` under Custom repositories as type **Integration**. See the [official Marketplace custom repository instructions](https://www.home-assistant.io/integrations/marketplace/#custom-repositories).
3. Install the latest stable release, currently **[v0.7.2](https://github.com/CaneTLOTW/sv_dashboard/releases/tag/v0.7.2)**. Do not choose an untagged development branch.
4. Follow the Marketplace setup/restart prompt. If needed, use **Settings → Devices & services → Add integration → SV Dashboard**.
5. Select the configured Stellantis vehicle and choose modules/options. Refresh the client and open the generated dashboard.

Marketplace is built into Home Assistant; do not install legacy HACS on 2026.11 or later.

## Install through legacy HACS (Home Assistant 2026.5–2026.10)

[![Open the SV Dashboard repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=CaneTLOTW&repository=sv_dashboard&category=integration)

1. Open HACS and its Custom repositories menu.
2. Add `https://github.com/CaneTLOTW/sv_dashboard` as category **Integration**.
3. Download the latest stable release (v0.7.2).
4. Restart Home Assistant and open **Settings → Devices & services → Add integration → SV Dashboard**.
5. Select the vehicle and options, refresh the client and open the generated dashboard.

## Upgrade from HACS to Marketplace

Home Assistant 2026.11 migrates existing HACS installations, including eligible custom repositories. Follow the [official migration guide](https://www.home-assistant.io/integrations/marketplace/). Keep SV Dashboard and its config entries in place. If the custom repository is missing after migration, reconnect GitHub if prompted and add its URL again; check installed version and update discovery. Do not delete history, change the integration domain or duplicate frontend resources.

Marketplace retains the existing update entity IDs. For your own templates that enumerate the store, use `integration_entities('marketplace')` on Home Assistant 2026.11+ rather than `integration_entities('hacs')`. Restart requirements now appear in **Settings → System → Repairs**; an empty update entity `release_summary` is not proof that no restart is needed. SV Dashboard itself reads its installed package version and the Home Assistant resource registry, and does not read HACS private storage or call the removed `hacs/` WebSocket API.

An owner-installed exact development candidate may differ from the latest published release shown by Marketplace. Keep the candidate's actual backend/frontend identity separate from store metadata. Do not use Update or Re-download to replace an acceptance candidate with a public release unless that version change is intended. Published stable/beta tags remain the supported route for external users.

## Migration from e-C3 Dashboard

SV Dashboard uses the new Home Assistant domain `sv_dashboard`. It is a separate integration, not an in-place rename of `e_c3_dashboard`.

For migration testing:

1. leave the old e-C3 Dashboard installed temporarily;
2. install SV Dashboard separately;
3. configure the same upstream Stellantis vehicle;
4. compare dashboard, history and controls;
5. remove the old integration only after the SV installation is confirmed.

Old e-C3 config entries are not silently rewritten into the new domain.

## Frontend resource model

SV Dashboard registers one package-owned Lovelace resource:

```text
/sv_dashboard/frontend.js
```

The dashboard strategy and bundled custom cards are internal ES modules loaded through this entry point. Do not manually register individual package modules.

Marketplace serves the four external dashboard-card dependencies from `/local/community/`. Existing `/hacsfiles/` aliases continue to work. Follow Home Assistant's repair guidance for YAML resources; edit an existing YAML entry if needed rather than adding a second registration. SV's preflight accepts both prefixes and checks registered JavaScript-module resources. Its own `/sv_dashboard/frontend.js?v=<version>` is served by this integration and must not be moved to `/local/community/` or registered twice. Registered resources and cards actually loaded by the browser are separate checks.

After a frontend update, restart/reload Home Assistant when required and hard-refresh the browser or fully reopen the mobile app if it still serves an older module graph.

## More than one vehicle

Add one SV Dashboard config entry per Stellantis vehicle. Each entry owns its selected device, generated dashboard, derived/canonical data and notification/wake-up state.

The dashboard strategy stores the explicit config-entry ID, so multiple vehicles do not depend on dashboard order or VIN-shaped entity-name guesses.

The compact card can be bound to a specific entry:

```yaml
type: custom:sv-dashboard-vehicle-overview-card
entry_id: YOUR_CONFIG_ENTRY_ID
```

With only one SV Dashboard entry, `entry_id` is optional.

## Capability-based views

SV Dashboard only shows features supported by the selected vehicle's mapped capabilities.

- Electric vehicles can expose SOC, electric range, charging and battery/SOH views.
- Hybrids may expose electric and fuel capabilities independently.
- Combustion vehicles can expose fuel level/range/consumption without electric-only charging or traction-battery analytics.
- Missing battery capacity/residual data is treated as unknown; no fixed e-C3 capacity is substituted.

See [Vehicle capability matrix](VEHICLE_CAPABILITY_MATRIX.en.md).

## Notifications

Notifications remain inactive after installation.

To enable them:

1. open **Settings → Devices & services → SV Dashboard → Configure**;
2. enable the notification/recipient module if needed;
3. select one or more available Notify services;
4. reload the config entry if requested;
5. enable the desired notification master/topics/recipient switches in the generated **Notifications** view.

A discovered Notify service is only a choice; discovery never opts it in automatically.

Thresholds, delays and quiet hours are package-owned Number/Time entities. See [Notifications and wake-up](NOTIFICATIONS_AND_WAKEUP.en.md).

## History and retention

SV Dashboard combines:

- canonical Stellantis server history for retained trip/charge records;
- a restart-safe package store for local/observed session data;
- Home Assistant Recorder for HA-side state/tracker history;
- Home Assistant long-term statistics for supported aggregate/statistics cards.

The **History display window** defaults to 2,160 hours (90 days). It is only a query/display limit and does not change Recorder retention.

If you need 90 days of Recorder-backed data, configure Recorder accordingly. SV Dashboard does not change `purge_keep_days`, Recorder filters, database backend or purge schedule.

## Data quality expectations

SV Dashboard distinguishes direct upstream values from derived estimates and from behavior-qualified live values:

- mileage/odometer deltas are used only where the relevant calculation can trust the vehicle's observed update timing; a mapped odometer can be live on one vehicle and end-of-trip on another;
- SOC × capacity energy is an estimate and requires trustworthy vehicle-specific capacity;
- charging power derived from SOC/time is an estimate;
- server-trip GPS lines can be start-to-stop approximations rather than complete routes.

Implausible upstream rows can be excluded from derived metrics while raw source values remain available for diagnostics.

## Troubleshooting

### Missing custom card / setup page

Verify Bubble Card, Button Card, ha-map-card and layout-card are installed **and loaded** as Lovelace resources. Follow Marketplace or HACS restart prompts, then hard-refresh the browser.

### Dashboard still shows an old frontend

Confirm the current SV Dashboard version is installed and `/sv_dashboard/frontend.js` is the registered package resource, then hard-refresh the client.

### Vehicle cannot be selected

Verify Stellantis Vehicles is configured, compatible and exposes mileage and tracker entities for the selected device. Battery entities are not a universal prerequisite.

### Battery-specific features are missing

Check whether the selected vehicle actually exposes the relevant electric/battery entities. Hybrid and combustion vehicles can validly omit battery capacity/residual/SOH data.

### Normal telemetry works but remote values are unavailable

Check the upstream Stellantis Vehicles authentication/session/config-entry health first. Remote-channel availability can fail independently of ordinary telemetry.

### History is shorter than the configured window

Check Recorder retention and include filters. SV Dashboard cannot recreate Recorder history already purged.

## Updating

Install updates through **Settings → Updates** / Marketplace on 2026.11+, or legacy HACS on older supported releases. Follow restart prompts and refresh browser/app cache after frontend changes.

The optional local OAuth helper follows the **App store**, not Marketplace. It is a separate application and does not install or update SV Dashboard. If Stellantis Vehicles has an explicitly maintained local authentication patch, an ordinary Marketplace update can replace that integration's files: follow the patch's exact-version installation procedure before accepting another Vehicle release. SV does not manage or rewrite that patch.

For public beta testing, enable the repository's **Pre-release** switch. The published [v0.7.3-beta.2](https://github.com/CaneTLOTW/sv_dashboard/releases/tag/v0.7.3-beta.2) is distinct from unpublished development candidates. Never install moving `develop` as an external update.

Stable `v0.7.2` preserves the v0.7.1 canonical trip-history fixes and adds server-SOC / historic-capacity energy estimates, always marked estimated; see [#130](https://github.com/CaneTLOTW/sv_dashboard/issues/130). The previous `v0.7.0` release was withdrawn. Independent active-charging and external DS N°4 Hybrid validation are still pending.
