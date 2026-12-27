# Vehicle capability evidence matrix

This document records **observed vehicle/API capabilities and behavior**, not assumptions based on brand, platform or model name. Stellantis payload shape and refresh semantics can differ by powertrain, model year and even closely related vehicle generations.

The matrix is evidence for architecture decisions. It is **not** a model-name lookup table for runtime behavior.

## Maintenance contract

- Update this matrix whenever a new real vehicle, model year or materially different upstream payload is validated.
- Record only evidence actually observed in runtime, a sanitized fixture/export or a tester report.
- Use `confirmed`, `absent`, `reported-historical`, or `unknown`; do not infer a capability from a related model.
- Keep **field presence** separate from **behavioral semantics**. A field can exist but still be unusable for a live metric.
- Keep **live/current** data separate from **completed-trip/server-history** data.
- A missing or untrusted capability must make SV Dashboard degrade safely; it must not be replaced by an invented value.
- When a feature is based on a configured nominal value or other fallback rather than an upstream measurement, state that explicitly.
- Link the canonical Issue/test source rather than private exports, VINs or location data.
- Prefer the privacy-safe [Vehicle capability audit](VEHICLE_AUDIT.md) for new tester vehicles when available; an audit remains evidence for that exact vehicle/runtime only.

## Payload / field capability evidence

| Vehicle / model year | Powertrain | Electric SOC / range | Fuel level / range | Live fuel consumption field | Completed-trip fuel consumption | Battery SOH capacity / resistance | `kinetic.moving` / speed | Odometer | 12 V battery | Alarm field | Preconditioning | Charging | Notable extra status fields | Evidence / notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Citroën ë-C3 CC21, owner runtime | BEV | confirmed | n/a | n/a | n/a | **confirmed**: upstream 2026.9.3 maps SOH capacity/resistance; accepted runtime sample 94% / 100% | unknown / no product contract | confirmed | confirmed upstream entity/path where exposed | confirmed present; semantics not validated | confirmed | confirmed | battery load capacity confirmed; accepted runtime 42.1 kWh | Owner runtime + #70. Raw status exposes battery health/load aliases and canonical upstream mappings. |
| DS N°4, MY2026, tester current vehicle | PHEV | confirmed; completed-trip SOC/range boundaries were duplicated as final values in two 2026-10-01 samples and are not independently trustworthy | confirmed | **absent** in the dedicated 19 Sep trip log: no `consumptions.instant` in 52 status responses, including active-trip samples | confirmed in previously supplied completed-trip fixture | **absent** according to tester and dedicated status log | **absent** in the dedicated status log | confirmed | confirmed raw battery-voltage field | confirmed present | confirmed | confirmed | thermic coolant/oil/air temperatures present | External tester #2 plus sanitized 19 Sep trip/charge logs; boundary duplication report and generic resolver fixture in #118. |
| DS4 E-Tense Hybrid 225, MY2022, tester historical vehicle | PHEV | confirmed | confirmed | **confirmed present but not proven useful**: `instant=0.0` even while `kinetic.moving=true` and speed is nonzero in the supplied drive log | confirmed present in Trips response, but supplied sample is 0.0 | **confirmed**: supplied sample capacity 95 / resistance 23 | **confirmed**: `kinetic.moving`, speed, acceleration | confirmed | confirmed raw battery-voltage field | confirmed present | confirmed | confirmed | lighting system, belt status, driving mode, engine speeds present | External tester #2 + sanitized 6 Jul historical DS4 log. |

## Native charge limit and SSDP (2026-12-25 review)

- Peugeot E-308 MY2025/2026: native 80% charge limit **reported present** in upstream by the reporter of [#144](https://github.com/CaneTLOTW/sv_dashboard/issues/144). Actual entity mappings/command outcome have not been independently observed. Upstream PSA source exposes binary `battery_charging_limit` (Partial), `charge_limit_on` (daily) and `charge_limit_off` (trip) buttons. Distinguish from the software number/switch pair and from the variable vehicle-held number on other clients. No model-specific assumptions.
- The [SSDP development client](https://github.com/andreadegiovine/homeassistant-stellantis-vehicles/blob/da6f1e869356ea56a6f75b179518b549b436da20/docs/SSDP.md) is not yet a stable release. Upstream documents shared PSA-shaped entities, REST polling, no live MQTT, no charge limit/schedule and last-trip lookup. No SV runtime validation on an SSDP vehicle exists; full paginated history is not exposed by the inspected client. Retain local history and use only mapped capabilities. Do not equate last trip with historical coverage.
- [Upstream #745](https://github.com/andreadegiovine/homeassistant-stellantis-vehicles/issues/745) reports an ë-C4 cable-state flip with unchanged source timestamp despite EVSE connection. This is reporter evidence, not proof of MQTT origin. Do not reinterpret it as a confirmed physical unplug or invent a source timestamp. [#762](https://github.com/andreadegiovine/homeassistant-stellantis-vehicles/issues/762) proposes charging inference and automatic command retries; not merged or validated in SV. See the [upstream review](UPSTREAM_REVIEW_2026-12-25.md).

## Behavioral semantics evidence

Presence alone is not enough for calculations. The following behaviors were observed directly.

| Vehicle / model year | Active-trip signal observed | Odometer behavior during active trip | Live fuel-consumption usability | Alarm behavior observed | Behavioral classification |
| --- | --- | --- | --- | --- | --- |
| Citroën ë-C3 CC21, owner runtime | Server Trip History gives authoritative trip boundaries; no live-distance contract is assumed | **Delayed/end-of-trip.** Two genuine trips showed no recorded odometer change during the authoritative trip window; first new value arrived about 55 s and 73 s after trip end and matched the completed trip distance. | n/a | semantics still unknown | `odometer=end_of_trip` |
| DS N°4, MY2026 | `ignition=StartUp` during both dedicated test drives | **Live.** First drive: 2369.1 → 2369.3 → 2369.9 → 2370.7 → 2371.3 km while `StartUp`; second drive: 2371.6 → 2371.9 → 2372.4 → 2373.0 → 2373.9 → 2374.4 → 2374.8 km while `StartUp`. | **Unavailable:** the live field is absent, not merely zero/unavailable. | `Inactive → Active` after opening/entering; remained Active through both drives and a final Start/Stop; returned Inactive only after leaving/closing. This does **not** support interpreting `Active` as a triggered theft alarm. | `odometer=live`; `fuel_instant=absent`; alarm semantics vehicle-specific/unresolved |
| DS4 E-Tense Hybrid 225, MY2022 | `ignition=StartUp` plus `kinetic.moving` and speed | **Live.** Supplied drive log shows 63683.5 → 63685.2 → 63687.1 km during the first drive and 63689.2 → 63690.7 → 63692.2 → 63694.1 → 63695.4 km during the second. | **Present but untrusted for live display:** `instant=0.0` while vehicle is moving at nonzero speed. | Active throughout supplied window; semantics not established from this sample alone. | `odometer=live`; `fuel_instant=present_untrusted` |

## Completed-trip speed units (2026-11-04 evidence)

- **Confirmed from sanitized DS4 historical fixture:** `kinetic.avgSpeed=3.12` for 2.9 km in 929 s corresponds to **m/s** (11.23 km/h), not 3.12 km/h.
- **Reported publicly for Peugeot e-208 MY2024 and MY2020:** upstream integration Issue [#703](https://github.com/andreadegiovine/homeassistant-stellantis-vehicles/issues/703) describes API values already in **km/h** (21 km in 1,598 s, reported 47.31; multiplying by 3.6 displays 170.32). This is reporter evidence, not an independently captured raw payload for every model.
- **Reported for Citroën ë-C3:** legacy Dashboard report #42 (linked from [SV PR #122](https://github.com/CaneTLOTW/sv_dashboard/pull/122)) and cross-reference to upstream #703. Exact raw payload units have not yet been captured for this car.
- **Canonical policy:** match physical trip distance/time first; validate raw `kinetic.avgSpeed` interpreted as either km/h or m/s against independently derived km/h, without model-name branching. Preserve selected `speed_source`, fall back to distance/duration when ambiguous or inconsistent, and refuse unverified units if the physical timing evidence is absent.

## Architectural consequence: canonical metric strategies

SV Dashboard must not make the generated dashboard branch on model names. Instead, each user-facing metric should have a **canonical strategy** with explicit availability, provenance and quality.

Recommended runtime metadata per canonical metric:

- `available`: source exists now;
- `source`: e.g. `upstream_status`, `server_trip`, `reconstructed`, `configured_fallback`;
- `freshness`: timestamp/source age when known;
- `quality`: `direct`, `validated_behavior`, `fallback`, `untrusted`, `unavailable`;
- `live`: whether the value is proven to update while the relevant activity is in progress.

The frontend should consume canonical metrics and their quality metadata. It should **not** know that a DS N°4, DS4 or ë-C3 behaves differently.

### Example: current-trip distance

Use a strategy, not a vehicle special case:

1. If odometer behavior has been validated as `live`, current-trip distance may be calculated from fresh odometer minus the trip-start odometer.
2. If odometer behavior is `end_of_trip`, do not display an odometer-derived live trip distance.
3. Once the authoritative server trip exists, use its server-reported distance for the completed trip regardless of the live strategy.
4. If behavior is still unknown, fail closed and leave live trip distance unavailable.

### Example: live fuel consumption

1. A present field is not sufficient.
2. Show a live value only after a fresh, plausible runtime value has been observed during combustion-engine driving.
3. DS N°4 currently classifies as `absent`.
4. The historical DS4 currently classifies as `present_untrusted` because its field remained 0.0 while the vehicle was demonstrably moving.
5. Do not synthesize a user-facing live l/100 km value from coarse fuel-level percentages.

### Example: live charge sample time and charge-curve provenance

1. Preserve a vehicle/upstream payload timestamp whenever the mapped charging metric exposes one; it remains the measurement/source-time provenance.
2. Preserve Home Assistant observation time and local `received_at` **separately**. They describe when SV actually observed a state, not when the vehicle claims the measurement was produced.
3. Keep SOC and residual-energy timestamps separate. A Battery/SOC timestamp may time only a SOC delta; a residual-energy timestamp may time only a residual-energy delta.
4. Source-time equality alone is not payload identity. If Stellantis reuses one source timestamp while HA later observes a real SOC/residual value change, SV must retain that later observation as a new sample rather than folding an hour-long charge into one point.
5. Entity fan-out from one payload may still be coalesced when it is bounded in time and comes from different mapped charging metrics. A repeated update from the same metric is a new observation.
6. When a metric value changes but its upstream timestamp does not advance, a bounded HA observation-time delta may be used for the calculation with explicit `home_assistant_fallback` provenance. This does not rewrite the original source timestamp.
7. Battery-side power from a positive residual-energy delta is preferred when the residual itself advances and the result is plausible. An unchanged/coarsely quantized residual must not suppress the whole-percent SOC × trustworthy-capacity fallback.
8. Tiny/non-positive derived values are **unavailable**, not a measured 0 kW. The current package threshold is 0.1 kW.
9. Freshness of a derived current-power estimate is based on the recent observation/derivation time, while its source measurement time remains separately exposed for diagnosis.
10. Retrospective session average power is not instantaneous current power. If there is no defensible recent delta, the live kW value remains unavailable.
11. Battery-side power already derived from trustworthy deltas is preferred for the displayed charge curve, and compact curve samples retain both source and observation times.

This is a provenance rule, not a vehicle-model rule. It applies wherever the upstream integration exposes usable source timestamps and energy data.

### Example: alarm/security state

- Presence of `alarm.status.activation` does not establish user-facing semantics.
- For the DS N°4, `Active` correlates with the open/unlocked-use lifecycle in the dedicated test and therefore must not be presented as “theft alarm triggered”.
- Until semantics are established across more vehicles/events, keep this field diagnostic or neutrally labelled and do not drive safety automations from it.

## Proposed behavioral capability states

Some capabilities cannot be discovered from schema/entity presence alone. Track these as evidence-backed behavioral states per config entry:

| Capability | States | Meaning |
| --- | --- | --- |
| `odometer_update_mode` | `unknown`, `live`, `end_of_trip` | Whether mileage can support current-trip distance |
| `live_fuel_consumption_quality` | `unknown`, `absent`, `direct`, `untrusted` | Whether live l/100 km may be shown |
| `alarm_semantics` | `unknown`, later evidence-defined states only | Prevents interpreting mere field presence as a safety event |
| `movement_signal` | `kinetic`, `ignition`, `none/unknown` | Best observed current-driving signal |
| `soh_source` | `direct`, `absent`, `unknown` | Whether SOH may participate in capacity calculations |

These are **behavior/profile properties**, not hard-coded model capabilities.

## Cross-vehicle rules derived from the evidence

1. **Capability-gate, never model-gate by default.** Model/vehicle-class special cases require repeated evidence that runtime capability/behavior discovery cannot express the difference.
2. **Field presence and field usability are separate.** The historical DS4 proves that a field can exist yet still be useless for a live calculation.
3. **Current/live values and completed-trip values are separate contracts.** A completed trip can contain useful consumption/distance even when the live status path is absent or delayed.
4. **Polling cadence is not equivalent to trip provenance.** Server trips own completed-trip start/stop/distance; local live metrics remain limited by upstream refresh behavior.
5. **SOH is optional.** If a nominal battery-capacity fallback is configured and a trustworthy SOH-capacity percentage exists, SV may apply it. Missing SOH must not block the feature.
6. **Odometer-derived current-trip distance is behavioral.** The N°4 and historical DS4 support it; the owner ë-C3 does not. Never assume it from an odometer entity alone.
7. **Alarm values require semantic validation.** Presence or an `Active` value alone is not enough to call it a triggered alarm.
8. **Raw mileage is source evidence, not the driven-distance LTS contract.** Package-owned Canonical mileage remains the monotonic Home Assistant statistics counter.
9. **The frontend should stay simple.** Complexity belongs in canonical metric/source selection, not duplicated card layouts or per-model JavaScript branches.
10. **Vehicle source time outranks HA receipt time for telemetry deltas.** Keep receipt time for diagnostics/fallback, but do not let it silently replace an available upstream timestamp in charge-power or curve calculations.

## Open evidence requests

- DS N°4 MY2026: validate the next real refuel against the current Fuel History implementation.
- DS N°4 MY2026: final French runtime wording/layout check on the next frozen external prerelease.
- DS N°4 / historical DS4: obtain more natural alarm/security-state samples before assigning a user-facing semantic label.
- Additional Stellantis vehicles: collect odometer update mode and live-fuel-consumption quality because the current evidence proves both are vehicle-dependent behaviors.
- Owner ë-C3: no further odometer test is required unless a future upstream/API change materially changes behavior.

Canonical external vehicle test thread: #2.


## Citroën ë-C3 Aircross charge-limit controls (2026-11-08 report)

- [#132](https://github.com/CaneTLOTW/sv_dashboard/issues/132): confirmed in the reporter's SV 0.7.2 / Stellantis Vehicles 2026.10.3 / Bubble Card 3.4.3 installation that separate numeric target and enable switch are exposed. The reporter observed a stop near 80% with HA charge limit enabled; native 80%-limit-off command timed out. Native command support remains unknown, not inferred from HA limit behavior. No model-specific runtime branching.
- Bubble Card 3.4.3 slider default tap toggles non-sensor entities; SV sets explicit more-info for numeric controls and toggle only for a switch. Actual vehicle retest pending. The reporter also confirmed the optional-maintenance API audit failure predates upstream 2026.11.2.

## Climate source freshness (2026-11-26 owner runtime)

- **Confirmed:** HA restore/restart can renew `last_changed` for a retained ON state without renewing the underlying localized climate-field source timestamp. The observed UI-only false activation is reproduced in [#136](https://github.com/CaneTLOTW/sv_dashboard/issues/136#issuecomment-7204668180). Physical HVAC activity and initiator of the earlier start command remain **unknown**.
- **Confirmed field presence:** the localized `Zuletzt aktualisiert` exposes `preconditioning.airConditioning.createdAt` in the observed integration. MQTT status changes may arrive without a newer REST field timestamp. A source-dated independent MQTT event is not established by this evidence.
- Presentation policy: neutral idle when source evidence is insufficient; fresh source-stamped ON permits active display; color is inferred from the last available numeric temperature regardless of age or source timestamp (beta.20); when no valid numeric value is exposed, the generic active icon remains. This is a display heuristic, not a reported HVAC mode. Receipt/restore time and command acknowledgement do not prove current physical operation. The scheduler ledger is separate.

## Scheduled climate result confirmation

Use a newer offset-aware climate-field source timestamp after dispatch for a positive result; HA restore/receipt timestamps and command acknowledgement alone are insufficient. A genuine MQTT-only change without updated field source time remains unconfirmed. A scheduled departure is a planning deadline, not a verified cabin-temperature or completion ETA. The Hero preview uses local departure planning, never a new vehicle API request.

## Automatic climate battery use (beta.20)

The SOC delta is an estimated net battery loss, not a metered heater-only consumption. Only a confirmed automatic climate occurrence with a field-dated pre-dispatch baseline and a post-OFF SOC sample within five minutes, continuously observed engine off, cable off and charging off, may produce a delta. Unknown signals, observed conflicting activity, restart and missing samples are not measurable. The observation does not trigger wakeups, requests, commands or change scheduler decisions. Owner reports that the active indication in the 27 November screenshot corresponded to the scheduled 12:30 departure; outdoor temperature updates are irregular (reported by owner, exact timestamp not verified).

## Scheduled confirmation and cleanup (beta.21)

Confirmation window up to ten minutes after dispatch, capped at departure. No second command based on missing/late response, as rejection/idempotency is not established. An attempted call that errors may still have reached the vehicle; await source evidence. Positive confirmation deletes only the unchanged matching one-off; exceptions retained for the original date, execution and SOC tracking independent of profile lifetime.

## Bounded climate retry (beta.22)

Owner explicitly requested one redundant start when no activity is known at +5 minutes. Reuse current local telemetry and all dispatch gates; no retry on known ON/unknown, observed ON since dispatch, observed HA stop or changed stop button, missing stop observation, disarm/changed profile, restart or existing retry claim. Persist claim before pressing the same mapped start button, recheck immediately before sending. The original ten-minute confirmation deadline is not extended. Unobserved external app commands and duplicate-start behavior at the vehicle are not independently verified.

## Remote-command authorization (2026-12-16 owner UI evidence)

- **Confirmed UI evidence:** owner-provided screenshots showed recent vehicle-data
  updates alongside an unavailable remote connection and wake-up control. After
  the owner completed remote reauthentication with the SMS code and personal PIN,
  the UI reported the remote connection as connected and exposed wake-up and
  preconditioning start/stop controls again. Screenshots remain private.
- **Unknown:** physical execution of a new preconditioning command, the exact
  currently installed upstream commit, and the vehicle-specific subscription
  record were not independently verified in this source-development session.
- **Interpretation:** vehicle-data updates and remote-command availability are
  separate observations. This owner's recovery supports investigating remote
  authorization, but an unavailable entity alone must never be classified as an
  expired subscription, invalid OAuth token or `remote_commands=false`.
- **Dashboard policy:** consume the existing mapped connection state, explain
  absent mapping separately, and navigate to Stellantis Vehicles for sign-in
  management. No independent OAuth stack, credential storage, command probe or
  automatic reauthentication is added. A connected state keeps neutral guidance.


## Range calibration and DC comparison — portability review

The range model is a BEV planning feature; no powertrain capability is inferred
from an owner-specific vehicle model. Historical distance/duration, consumption,
SOC and time-qualified capacity are separate evidence channels. Missing energy
may be derived only via the existing qualified historic-capacity or matched
local paths. The current mapped temperature observation covers a bounded
forward interval, never historical weather by assumption. Missing coverage
remains unknown. A fitted speed coefficient is accepted only after independent
earlier-days/day-sum validation; insufficient high-speed distance is explicitly
extrapolated. Non-PSA/SSDP last-trip-only clients do not expose the paginated
server history contract, so local-only observations can provide a separately labelled conservative scenario,
not an equivalent fitted model. The real local-only lifecycle remains unverified. DC comparison requires completed observed
SOC timelines and capacity, not reconstructed parking windows. No inferred
battery temperature or vehicle-specific charging behavior is introduced.


## Operator-selected recovery (2026-12-28)

The owner runtime on 383b16e was reported to contain the operator-selected
SQLite trip reader absent from beta.34; this is a package compatibility
regression, not new evidence of a particular vehicle capability. Beta.35
restores the original gap-only recovery path with immutable evidence,
unambiguous matching, duplicate prevention and compact-statistics tests.
Actual recovered-trip display and cohort coverage still require acceptance
against the owner archive; no model-specific behavior is inferred.
