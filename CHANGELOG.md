# Changelog

## 0.7.3-beta.35 — Preserve operator-selected trip recovery

- Restore the existing `operator_local_trip_recovery` SQLite read path from the deployed beta.26 recovery commit, with digest/identity checks and ambiguous revisions excluded.
- Rebuild uniquely corroborated odometer gaps after loading retained recovery evidence, including when the raw archive has not changed and upstream is unavailable. Deduplicate live and selected local evidence; when the actual server trip arrives it replaces the derived gap.
- Include recovered trips once in the canonical statistics and range cohort; retain the prior committed server cohort on recovery read failure. Expose read status and aggregate selected-record count. No migration or destructive rewrite of originals.
- Preserve the existing offline recovery utility and add end-to-end startup, archive, statistics, idempotency and read-only tests. No new vehicle requests or frontend changes beyond the resource version.

## 0.7.3-beta.34 — Local statistics evidence and archive recovery

- Reuse the per-vehicle SQLite evidence archive for compact, versioned trip calculation inputs, exact-interval temperature associations and observed charging boundaries. Raw trip and charge-curve Stores remain authoritative and unchanged.
- Read retained HA temperature and historically time-qualified capacity observations after Recorder retention expires. Recover unambiguous rolled-off local trip evidence without inventing timestamps, energy, or temperatures.
- Restore an explicitly archive-labelled statistics cohort when no canonical server archive is available, without claiming server readiness or inserting derived rows into raw history. An empty upstream response does not delete the committed cohort; authoritative local invalidation supersedes its pointer, not immutable evidence.
- Include facts and atomic snapshot pointers in the existing SQLite online backup. No additional DB file, API request, vehicle wake-up or new dashboard view.

## 0.7.3-beta.33 — Evidence-based range and DC charging comparison

- Use qualified historical battery capacity and server SOC boundaries to estimate missing trip energy, after local evidence and without modifying raw records. Monthly energy coverage and estimated-energy share can increase; measured-only statistics retain their previous semantics.
- Calibrate consumption, cold-start and speed effects against earlier-day trip observations with walk-forward validation. Expose data coverage, extrapolation and separate archive/local-only scenarios instead of requiring a complete historical import.
- Add 50/80/100 km/h average-speed range presets and a separate vehicle-reported autonomy figure; compare up to three completed observed DC charging sessions in the existing charging history view. No new vehicle requests or dashboard views. Hybrid and AC behavior remains unchanged.

## 0.7.3-beta.32 — Hero review and native 80% limit

- Finish the compact Hero's first render even when the selected vehicle disappears while Home Assistant's card helpers load; avoid mounting a detached implementation.
- Expose the upstream native 80% charge-limit binary sensor and its explicitly mapped enable/disable buttons separately from the software number/switch control (#144). No invented vehicle capability or automatic command.
- Record the 2026.12.1 / SSDP develop compatibility review and add a fail-closed regression for last-trip-only clients. No unsupported SSDP historical API calls or upstream authentication changes.

## 0.7.3-beta.31 — early Hero startup (phase 1)

- Register permanent lightweight compact and dual-energy Hero shells through the Home Assistant frontend extra-module API, with the existing single Lovelace resource as a fallback.
- Preserve public card names, editor, latest config/state, card size and existing renderers; wait for Button Card before building the compact Hero. Show a fixed-area loading placeholder, late-dependency hint and explicit page reload on actual import/render failure.
- No changes to vehicle commands, data collection, global dashboard readiness, full language loading or cache policy. Cold-cache/browser acceptance remains required; phases 2 and 3 are tracked separately in #145.

## 0.7.3-beta.30 — persistent dashboard registration and recovery

- Share Home Assistant's existing Lovelace dashboard collection for creation and metadata updates. Independent collection instances could overwrite each other's delayed whole-catalog writes when several vehicle dashboards were configured.
- Check the saved dashboard registration instead of treating the onboarding marker as proof that the page still exists. Recover a package-owned missing page at its existing URL while preserving surviving layouts, vehicle targeting and unrelated dashboards. Serialize SV setup across vehicles.
- Preserve known sidebar/admin restrictions. If an old marker has no visibility snapshot and the entire catalog entry has disappeared, recover with administrator access until the operator explicitly changes it in Settings → Dashboards. Leave conflicting routes, other strategies and user-managed dashboards untouched.
- Add offline behavioral regression coverage and document the narrow Core compatibility adapter in [Dashboard registration and recovery](docs/DASHBOARD_RECOVERY.md). Candidate only: real Home Assistant restart/browser acceptance remains required before publication. Internal frontend modules are unchanged and retain their existing content cache keys.

## 0.7.3-beta.29 — Marketplace distribution and setup guidance

- Use Marketplace in the dependency/setup instructions in all 18 supported languages, with the correct HACS fallback for Home Assistant versions before 2026.11. Refresh the frontend and changed translation-module cache keys together.
- Declare the optional cars/EVs Marketplace category in the integration manifest. Retain the shared `hacs.json`, the supported Home Assistant minimum, standard integration archive layout, and the package-owned `/sv_dashboard/frontend.js` resource.
- Document Marketplace migration, public update/repair interfaces, external-card resource aliases, catalog submission and the distinction between local acceptance candidates and published releases. No vehicle requests, authentication changes, store migration or automatic installation are introduced.

## 0.7.3-beta.28 — remote access guidance

- Explain the separate Stellantis Vehicles sign-in and remote-command setup in the existing Wake-up view, using the current mapped remote-connection entity. Missing mapping and unavailable/disconnected states receive guidance; a connected state keeps only neutral information. Reauthentication and subscription status are never inferred from an unavailable entity.
- Keep the Wake-up view accessible when its module is enabled but remote buttons are absent. Provide navigation to the owning Stellantis Vehicles integration in Wake-up and System settings; no authentication requests, vehicle commands, new polling or scheduler changes.
- Localize the guidance in all 18 supported languages and retain the beta.27 history browser and beta.26 public charge evidence. Candidate development only; no runtime installation is implied.

## 0.7.3-beta.27 — compact history browser

- Shared unobtrusive history menu for trip/charge overview cards: latest 30, 90, 180 entries, current year or inclusive custom dates, incremental scrolling in blocks of 30, fixed card height, preserved load depth and older curve deep links. Archived snapshots remain visibly separate from ready server history. No raw-data migration or upstream polling. Existing public charge evidence v2 source retained. Transport pagination is not part of this candidate.

## 0.7.3-beta.25 — immutable vehicle evidence journal

- Independent SQLite journal of selected mapped upstream sensor and button observations with original value, units and available timestamps; Recorder seed and hourly catch-up, local state event capture and minute flush. No interpolation or new upstream requests. Preserve local trip/charge/refuel revisions, charge samples, departure result/preparation and wake-up/notification history separately from bounded operational stores. Existing canonical calculations and scheduler behavior retained. Offline evidence recovery from verified same-vehicle Store snapshots.

## 0.7.3-beta.24 — independent history archives

- Separate per-vehicle raw trip archive retains IDs and distinct payload revisions; hydrate the derived history from it, including recovered historical rows. Offline non-overwriting recovery staging utility. Separate GPS point archive seeds retained Recorder observations and captures local tracker events, with hourly Recorder catch-up and no automatic pruning. Map shows observed points separately from approximate trip endpoints. No new vehicle requests or fabricated routes.

## 0.7.3-beta.23 — compact planner polish and history preservation

- Match planned A/C pill height to the other Hero badges; keep idle/active round button unchanged. Move configuration to the end of the management column after preview and execution history on desktop and mobile. Show installed backend version in Help and explicitly use a 24-hour clock in the planned badge.
- Full server-trip sync now merges all returned pages into local history by stable trip ID instead of deleting locally archived IDs absent from the upstream response. No restore or data migration; existing same-ID update behavior retained. Detailed Recorder GPS route retention remains a separate audit/recovery task.

## 0.7.3-beta.22 — bounded redundant climate start

- At most one retry for the same unconfirmed automatic occurrence, from five minutes after initial dispatch within the original ten-minute confirmation window. Requires unchanged enabled profile/authorization, a known OFF climate state and existing dispatch gates, plus continuous local observation of climate and the mapped stop button. No retry after observed activity, local stop, restart or claim; claim is durable and result notification remains single. A late confirmation can belong to either attempt. Unknown upstream idempotency remains a limitation; the retry may extend conditioning. No new polling.

## 0.7.3-beta.21 — delayed departure confirmation and early one-off cleanup

- Wait up to ten minutes after dispatch (never beyond departure) for source-dated ON, including ambiguous service failures after attempted dispatch. Evaluate on existing minute ticks; one result alert only. No blind resend on timeout: no independently proven command rejection/idempotency contract. Delete an unchanged one-off on confirmed start, otherwise at departure, retain history and same-day series exceptions without displaying or dispatching the hidden occurrence. Record missed armed one-offs even without a preparation record. Existing weekly profiles remain intact.

## 0.7.3-beta.20 — climate display temperature fallback

- Record estimated battery SOC loss per newly dispatched automatic climate occurrence in the execution history, from field-dated baseline and post-OFF samples. Only continuously observed parked, unplugged, non-charging sessions qualify; missing data, restart, driving/charging/cable activity or increasing SOC invalidate the estimate. No extra upstream queries or retroactive fabrication.
- Use the last available numeric outdoor temperature for the heating/cooling icon, without a freshness requirement. Retain generic active only for missing/invalid temperature. Climate ON freshness, pending, stop handling, scheduler confirmation and notifications are unchanged from beta.19. No extra polling or historical reads.

## 0.7.3-beta.19 — scheduled climate preview and result notifications

- Merge planned climate start into the Hero A/C badge; one-offs within the existing 14-day preview and weekly occurrences within three hours, hidden during pending/active or disabled automation. Shared local vehicle summary, no new upstream calls; EV and dual-energy Hero. Reorder navigation and clarify view icons.
- Send one terminal automatic departure result using existing alert recipients and quiet hours, with planned departure time, never a separate end notification. Confirm only from a new climate-field source timestamp after actual dispatch, not HA restore timestamps; MQTT-only updates without source time remain unconfirmed. Persist notification attempt before sending; no replay of old entries. No charge control or vehicle command path changes.

## 0.7.3-beta.18 — shared departure configuration

- Per-vehicle global minimum SoC for automatic climate starts (20–100%, default 20%), no profile-specific control. Existing legacy profile fields retained for compatibility; migration adopts the largest existing minimum or 20%, whichever is higher, so no existing reserve is lowered at upgrade. Existing profiles use the global value at execution; no charging control. Consolidate automatic climate authorization, global reserve and independent evening reminder into a collapsible configuration section below the quick planner. History and preview remain in profile column. Preserve scheduler gates and ledgers.

## 0.7.3-beta.17 — independent evening charging reminder

- Daily low-SoC warning uses its own adjustable 1–100% threshold, independent of departure profiles and scheduler enable. Existing reminder enabled/time and daily attempt guard retained; missing threshold defaults to 30% on legacy stores, without writing until normal persistence. Existing notification recipients, alerts and quiet hours remain in force. No charge or climate command. Profile minimum and target remain unchanged.

## 0.7.3-beta.16 — restore-safe climate presentation

- Do not treat HA `last_changed`, `last_updated` or `last_reported` as fresh vehicle climate evidence. A retained ON cannot become red again after restart. A newer stop suppresses older ON evidence. Pending confirmation requires a newer climate source timestamp, including local Hero requests; missing/old temperature yields generic active rather than an inferred heating/cooling color. Preserve neutral idle (not a physical OFF assertion), no question mark, and existing scheduler safety/ledger behavior. Add exact owner-restart regression fixture (#136).

## 0.7.3-beta.15 — departure planner card styling

- Remove the large outer white card from Departure Planning. Use two independent responsive stacks with theme-aware panels and section separators matching the vehicle overview. Profiles, execution history, preview and compact settings are visually grouped; the reminder moves below the history/preview in the management column. Narrow screens stack in reading order. No changes to scheduler, data, climate controls, authorization or profile operations.

## 0.7.3-beta.14 — compact departure planning and climate UX

- Replace persistent unknown/question mark with neutral idle presentation. Display recent reported ON (source timestamp or HA state transition up to 30 min) as heating/cooling inferred from last reported ambient temperature, or generic active when temperature missing. German source timestamp supported. Neutral idle is not a physical OFF confirmation; no change to scheduler safety checks, source confirmation ledger or raw telemetry. Recent start/stop button timestamps show pending up to three minutes; manual controls retain duplicate guard. Errors remain in command feedback/tooltip rather than replacing normal climate icon.
- Departure planning spans two HA sections on desktop, uses a two-column internal grid when wide, stacks on narrow screens, and moves automatic execution control into compact lower settings disclosure. Same single per-vehicle store and authorization; no automatic changes to profiles or enable state.

## 0.7.3-beta.13 — climate presentation and responsive statistics

- Restore inferred red radiator / blue A/C for active climate using recent source-stamped temperature (20 °C heuristic, not measured HVAC mode). Show neutral unknown for stale or missing climate source timestamps; no HA receipt-time fallback. Preserve manual controls and existing command guard. Apply presentation to EV and dual-energy Hero and Quick Actions.
- Split Statistics into two Home Assistant sections: health/mileage and consumption/range, retaining mobile stacking and existing graphs. No historical statistics mutation.
- Includes beta.12 automatic one-off expiry and prior scheduled wake-up. Runtime acceptance and the separate charge-grouping diagnostic remain outstanding.

## 0.7.3-beta.12 — automatic one-off cleanup

- Remove expired one-time departure profiles at their departure instant on the next scheduler tick, startup or dashboard request, including inactive one-offs. Preserve recurring profiles, execution records and preparation records for 30 days. An expired date-wide override is hidden but remains effective until local midnight, preventing an unexpected same-day series restart. Persist cleanup atomically with a revision change for removed profiles; no vehicle commands or changes to execution authorization.

## 0.7.3-beta.11 — scheduled climate preparation

- Prepare effective departures up to ten minutes before climate start. For stale upstream heartbeat, persist one wake-up attempt per occurrence and use the existing mapped wake-up path with a ten-minute recent-wake check. Re-evaluate source freshness until a bounded five-minute late-start deadline (never at/after departure); no duplicate climate commands and no bypass of existing profile gates. Record heartbeat age and preparation outcome. Failure push and per-field source freshness remain follow-up work.

## 0.7.3-beta.10 — full profile editor controls

- Add the same ±15-minute time stepper to the full profile editor, and ±5-unit buttons around lead-time and minimum/desired SoC sliders. Desired SoC remains optional (unchecked = null; enabling starts at 80%); no charge commands. Scroll the opened editor into view. Preserve the selected date and exact existing values.

## 0.7.3-beta.9 — quick departure time stepper

- Add −15 / +15 minute buttons beside the native time picker. Preserve the selected date, disable steps across midnight, retain exact minute editing and server-side future-start checks.

## 0.7.3-beta.8 — quick departure planner

- Add a one-time quick planner with today/tomorrow/custom date, suggested future time, optional all-series exception, default 20-minute lead and 20% minimum SoC, without required manual name. Reject past starts, DST gaps and duplicate active one-time departures on the server. Keep full profile editor and execution opt-in. Separate mobile action row, compact climate switch and periodic read-only refresh when no unsaved edits exist.

### Marketplace distribution and documentation (development)

- Document the built-in Home Assistant Marketplace from 2026.11 alongside legacy HACS; retain the 2026.5 minimum. Add the Marketplace repository badge, installation/migration/update steps, dependency categories and release/catalog checklist. Hide the default branch as an install option in shared HACS metadata where supported. No runtime code or existing release changes.

## 0.7.3-beta.7 — opt-in scheduled climate execution

- Add per-vehicle live climate execution switch, bounded due window, durable claims and command/vehicle-confirmation history. Default off; no automatic charging commands or native schedule writes. Require current upstream heartbeat, mapped available button, engine off and profile conditions; no blind retry. Improve iOS profile form with date/time sizing and lead/minimum SoC sliders.

## 0.7.3-beta.6 — mobile statistics and departure reminder

- Four mobile-friendly range sliders (SoC, ambient temperature, target distance and arrival reserve), exact distance still editable in advanced settings; unreachable arrivals shown as a dash. Clarify temperature trip-count label. Monthly chart uses rolling current-calendar 12-month window, trims months before first available data, shows internal/trailing gaps without fake zeroes, and fits mobile width.
- Includes departure profiles and opt-in configurable evening charge reminder through existing notification permissions/recipients/quiet hours. One persisted attempt per vehicle/date, valid next-morning profile after overrides, last reported SoC below profile minimum. No automatic climate or charging commands or native program sync (#135, #136).

## 0.7.3-beta.5 — experimental departure planning

- Add dedicated departure view with persistent per-vehicle profiles, weekly and one-off plans, per-date targeted or all-series exceptions, upcoming 14-day preview and neutral optional desired departure SoC. No artificial four-profile cap. Experimental preview only: no climate or charging dispatch, no EVCC dependency. Admin-only changes, revision guard, local HA timezone and DST handling (#136).

## 0.7.3-beta.4 — development: range planning and low battery information

- Add BEV range planning based on qualified own trips, with bounded temperature/startup model only after chronological holdout improvement; otherwise an explicitly assumed scenario. Adjustable SoC, SoH, current/new usable capacity, temperature, target distance, reserve, speed and route surcharge. No vehicle writes or range guarantee.
- Add low-battery guidance and model-specific Citroën ë-C3/ADAC evidence in Help; no guaranteed distance beyond 0%. Preserve existing Live layout. Includes beta.3 monthly chart.

## 0.7.3-beta.3 — development: monthly consumption statistics

- Add a BEV-only monthly consumption bar chart and drive-time ambient-temperature line in Statistics, retaining the existing rolling 500-km graph. Consumption uses distance-weighted qualified canonical trips; missing energy/temperature remains missing and coverage is disclosed. Temperature evidence uses bounded Home Assistant Recorder observations, not measured battery temperature. Retain matched per-trip summaries after Recorder expiry.
- Add a clearly labeled owner-reported winter heating hypothesis for the Frontera 44 kWh and an illustrative calculation, without claiming a manufacturer-confirmed heater or universal threshold (#135).
- Development only; owner beta.2 runtime and published release are unchanged.

## 0.7.3-beta.2 — acceptance candidate hardening

- Explicitly use more-info for numeric charge-limit taps (including the icon) and retain slider drag; only switch entities can toggle. Protect legacy mappings and missing capabilities (#132).
- Register the Strategy independently of internal card load completion; show a bounded localized module-load diagnostic if an import fails or stalls rather than preventing Strategy registration (#133). The reporter's specific environment still needs verification.
- Synchronize all affected cache/version contracts and owner-installer test with the candidate. Keep actual SOC reconstruction regression assertions intact.

## 0.7.3-beta.1 — owner history and control acceptance candidate

- Quarantine short overlapping odometer replays before canonical trip repair; retain raw server records and explicit exclusion provenance.
- Recover only unique, complete local trips that exactly bridge adjacent valid server odometer anchors; retain unresolved gaps rather than importing overlapping composite journeys.
- Treat the PSA maintenance endpoint as optional in the read-only vehicle API audit.
- Archive independently observed cable connection windows from Recorder. Group non-overlapping, compatible charge segments within the same confirmed connection in Charge History only; retain individual curves and zero-energy observations.
- Preserve the existing Live charging-card layout and refine its status text only when a previous positive segment and continuous connection are evidenced.
- Use a shared, immediate climate-command guard in the EV Hero, respect mapped button availability, and distinguish requested commands from confirmed state transitions.
- Owner runtime acceptance and current upstream validation remain required; this is not a stable release.

## 0.7.2 — stable: evidence-qualified server-SOC energy recovery (2026-11-05)

- Restores **SOC×historical battery-capacity estimates** for high-confidence completed server trips whose direct upstream electric consumption is zero and which lack a fully corroborated one-to-one local trip match. Explicitly labels all recovered results as estimates, preserving the upstream zero, raw telemetry, source and conflict provenance.
- Ensures the historical capacity sample predates the trip and is no more than **14 days old**; live capacity is not treated as proof of historical energy. Rejects weak or inconsistent SOC boundaries, incomplete/invalid trips and implausible energy per 100 km.
- Keeps measured positive upstream kWh authoritative and retains the matched-local SOC estimates recovered in v0.7.1. Neither the erroneous overnight local composite nor fabricated electricity figures are reintroduced.
- **Owner acceptance:** automatically synchronized **161 canonical trips**; **116 existing matched-local SOC estimates** retained, four trips used the new server-SOC fallback. Specifically confirmed 03 Nov 20 km = **4.587 kWh / 22.94 kWh/100 km**, 04 Nov 23 km = **5.004 kWh / 21.76 kWh/100 km**, and 02 Nov 23 km = **5.421 kWh / 23.57 kWh/100 km**. Browser confirmation: prior 0-kWh rows are no longer displayed in the checked trip history. These remain estimates, not independent meter measurements.
- Owner test: [Issue #130](https://github.com/CaneTLOTW/sv_dashboard/issues/130#issuecomment-6659166270), source [PR #131](https://github.com/CaneTLOTW/sv_dashboard/pull/131), merged SHA `1218ba7fc4355845f907f0460cf5082b18f9f6f6` validated in CI. Separate intermittent live-charging-state/curve issue [#127](https://github.com/CaneTLOTW/sv_dashboard/issues/127) remains unresolved and outside this release.

## 0.7.1 — stable: canonical trip history and measured-vs-estimated energy (2026-11-04)

- Repairs the 0 kWh canonical-history regression discovered during owner UI acceptance: one-to-one matched and internally corroborated local SOC/capacity energy estimates may now replace a contradictory direct zero or fill unavailable electric-trip energy. Every such estimate is marked estimated and given explicit source/conflict provenance; genuine unmatched zeros and positive direct measurements retain priority. The old local 43 km overnight composite is not accepted as evidence. See [#128](https://github.com/CaneTLOTW/sv_dashboard/issues/128). The correction was verified against the owner's running Home Assistant installation; [#128](https://github.com/CaneTLOTW/sv_dashboard/issues/128) documents the results.
- Fixes a Python `UnboundLocalError` in canonical trip field resolution: `start_soc`/`end_soc` are now always initialized before electric-energy provenance is branched, including when the server has a legitimate direct `0 kWh` energy measurement.
- Prevents one zero-energy trip from failing the entire server-history canonical rebuild and forcing the dashboard into legacy Recorder fallback (which contained uncorrected 3.6× trip speeds and a spurious 43-km overnight composite).
- Adds regression tests for direct zero-electric telemetry without local observations, electric-only trips and dual-energy / Hybrid classifications; preserves the zero-value semantics and raw server evidence.
- Owner runtime acceptance: automatic canonical sync succeeded with **159** trips; **114** trips recovered internally corroborated SOC/capacity energy estimates (not metered consumption). Three sample journeys reproduced **5.004 / 0.417 / 4.587 kWh** and **23.83 / 13.90 / 19.94 kWh/100 km**. Verified average speeds **47.7 / 53.2 km/h**, and the erroneous 43-km overnight composite no longer appears in canonical trips. The untouched local source evidence is preserved. See [#128](https://github.com/CaneTLOTW/sv_dashboard/issues/128) and [#127](https://github.com/CaneTLOTW/sv_dashboard/issues/127).
- Prevents `UnboundLocalError: start_soc` from aborting server-history updates when a legitimate direct 0 kWh is returned. Correctly reads the persisted local SOC pair `soc_start`/`soc_end` (with a legacy fallback) and rejects incomplete or inconsistent pairs.
- **Remaining limitation:** The live charging/status/curve inconsistency reported in [#127](https://github.com/CaneTLOTW/sv_dashboard/issues/127) was not retested during the final trip-history acceptance (no active charge). A missing charging ETA or current power is not claimed fixed.

## 0.7.0 — stable release: live charge curves, trip speed units and upstream history (2026-11-04)

Stable publication authorized by the maintainer after source and GitHub CI validation. **New 0.7.0 behavior has not yet passed an owner live/runtime acceptance round; external DS N°4 Hybrid feedback also remains pending.** Known owner trip-boundary anomaly: overlapping 04 Nov trips around 08:18, including a 14 h 28 min duration, still needs sanitized raw evidence. The stable channel is not proof that these issues are resolved. The immutable beta.40 prerelease remains available for comparison.

### Live charging curve SOC axis and browser freshness

- Prevents missing `residual_kwh` and missing `soc` values from becoming invented 0% points through JavaScript `Number(null)`; observed SOC stays authoritative when a residual source is absent or contradictory.
- Suppresses vertical, constant-SOC stored-power paths, allowing existing SOC-timeline reconstruction or explicit insufficient-data feedback rather than an invalid curve.
- Updates an ongoing charge directly from the history sensor's bounded, freshly received SOC samples without a full 90-day Recorder fetch on each SOC step; coalesces changes arriving during the initial history query for one follow-up load.
- Preserves distinct SOC percentages even when Stellantis reuses a source timestamp within a short multi-entity update fan-out window.
- Adds regressions for observed 63–67% and 61–71% sessions, contradictory zero residuals, missing SOC, and the in-flight refresh guard; cache-busts the charge browser module.
- No new recording points are invented. Real-vehicle acceptance is still needed to assess upstream SOC/reporting frequency and raw sample persistence.

### Upstream trip-history UTC filter compatibility

- Normalizes incremental history `since` values to an explicit UTC `YYYY-MM-DDTHH:MM:SSZ` timestamp at the shared native/legacy upstream transport boundary; prevents the unescaped `+` timezone offset from being decoded as a space by Stellantis Vehicles ≤2026.10.3 (upstream PR #706).
- Preserves the original two-hour incremental overlap, pagination, full sync and credential/session ownership; no upstream code modifications or new product settings.
- Adds transport regressions for UTC/positive offsets, Berlin summer/winter and autumn DST fold, missing offsets, native pagination and legacy encoded query strings.
- Associated compatibility work: [#123](https://github.com/CaneTLOTW/sv_dashboard/issues/123). Source CI accepted; runtime acceptance for the stable release remains pending.

### Completed-trip average speed mixed-unit compatibility

- Stops assuming Stellantis `kinetic.avgSpeed` is universally m/s. Uses completed-trip distance/duration to validate m/s versus km/h, preventing the 3.6× error reported by the e-208/ë-C3 community.
- Preserves validated `stellantis_mps` / `stellantis_kmh` provenance through canonical history and odometer repair; ambiguous or contradictory source units fall back to the independently derived speed with explicit quality flags.
- Adds regression coverage for real sanitized DS4 m/s and reported Peugeot km/h patterns, invalid distances, ambiguous units and missing boundaries. Included in the 0.7.0 release together with live charging and UTC safeguards.

## 0.6.0-beta.40 canonical trip/charge stabilization prerelease

- Finishes the canonical Trip History field resolver: physical server-trip identity remains authoritative, while SOC, electric range, fuel level/range and consumption boundaries are resolved independently from provenance-ranked local evidence.
- Restricts strong trip-boundary overrides to genuine Stellantis/upstream source timestamps close to the canonical server boundary. Home Assistant update time, receipt time and untimestamped legacy values remain fallback evidence only and cannot overwrite an existing server value.
- Adds a canonical charge-session evidence resolver so one physical charging interval stays one session even when local/Recorder/REST representations disagree about SOC, energy, power or type.
- Merges completed-charge fields independently with known-beats-unknown semantics, preserving richer Recorder/curve evidence instead of allowing a sparse finalization row to erase start SOC, energy, average power or charge type.
- Handles the real DS N°4 24→96 plus later 24→99 completion sequence as one physical AC session; conflicting end-SOC evidence no longer creates duplicate Charge History rows.
- Separates vehicle measurement/source time from Home Assistant observation time for charge samples. A frozen Stellantis timestamp can no longer collapse later real SOC/residual changes into one sample; only bounded cross-entity payload fan-out is coalesced.
- Restores recent stored charge curves when Stellantis reuses a stale source timestamp: the curve browser now reconstructs the SOC timeline from the persisted HA observation time first, with source time only as a legacy fallback.
- Marks the large live Status/Trip/GPS/Charge dashboard payload attributes as Home Assistant unrecorded attributes. They remain available live to Lovelace, while Recorder stores the compact native state only and therefore no longer rejects 18–180 kB attribute payloads.
- Keeps live charge power conservative: recent changed observations can use an explicitly marked HA-time fallback when source time is frozen, but retrospective average power is never exposed as instantaneous current power and upstream charging-rate km/h is never relabeled as kW.
- Enriches degraded active-charge metadata from later trustworthy same-session evidence, so transient `No`/Unknown charging mode does not remain the final charge type when Slow/Quick evidence later exists.
- Preserves exact-vs-sample charge-boundary provenance and marks sample-boundary energy as partial evidence rather than pretending it was measured at the physical plug-in/off edge.
- Suppresses an estimated maximum charge power when it is internally impossible (`max < average`) instead of fabricating a corrected maximum.
- Makes charge-start notifications truthfully distinguish an upstream Stellantis charge-end ETA from a locally estimated ETA and no longer renders transient `No` as a user-facing charge type.
- Makes scheduled wake-up during charging observation-aware: recent HA-observed charging telemetry suppresses a redundant 5-minute wake-up while stale recovery remains available.
- Keeps the beta.39 Recorder-backed Vehicle diagnostics feature intact and updates its documentation for the new charge observation/source-time contract.
- Makes the local owner QA harness opt-in: the normal generated dashboard stays production-like, while `?sv_owner_harness=1` or a valid `sv_owner_fixture` explicitly enables the local selector/context.
- Moves static JavaScript asset discovery off the Home Assistant event loop to remove the beta.40 owner-runtime blocking-I/O warning during integration setup.
- Classifies **Remaining battery energy** as Home Assistant `energy_storage` rather than cumulative `energy`, keeping its `measurement` state class valid for instantaneous stored battery energy.
- Bumps package/frontend generation to beta.40 and cache-busts the changed Charge History module; unchanged frontend modules retain their prior validated content keys.
- Published as immutable GitHub/HACS prerelease `v0.6.0-beta.40` from owner-validated product SHA `8926df0b439989a99d29e60c71d75c0f7590478a`; owner backend/runtime, browser UI and subsequent natural trip/charge use are accepted, while the external DS N°4 beta.40 follow-up remains pending.

## 0.6.0-beta.39 recorder-backed vehicle diagnostics candidate

- Adds a read-only, config-entry-scoped System timeline for bounded Home Assistant Recorder history, with 30-minute, 2-hour, 6-hour and 24-hour windows.
- Correlates mapped refresh interval, preconditioning, temperature, translated command status, optional remote availability, charging, battery level and recorded vehicle-data changes without treating command timeout as proof of vehicle unreachability.
- Preserves Home Assistant event time and approved source timestamps separately; never fabricates raw command result codes that upstream did not persist.
- Adds a compact mobile-friendly expandable timeline and bounded privacy-safe clipboard summary; no vehicle command, external request, log scraping or persistent diagnostic cache is used.
- Documents Recorder evidence and limitations, including the provisional beta.38 refresh selector, climate styling and separate charge-power fallback.
- Adds focused backend, privacy, event-order, time-bound, translation and mobile/desktop source-contract regression coverage.
- Bumps package/frontend generation to beta.39 and cache-busts the changed Strategy, i18n and diagnostics card modules.

## 0.6.0-beta.38 owner charging + settings UX candidate

- Fixes live AC charge-power estimation for vehicles that advance SOC/residual energy while reusing a stale Stellantis metric timestamp: source timestamps remain preferred, with the metric's own Home Assistant update time used only as a bounded fallback for timing a real value delta.
- Keeps the existing provenance diagnostics and marks that fallback explicitly as `home_assistant_fallback`; no upstream range-rate value is relabeled as kW.
- Replaces the System-view refresh-interval slider with compact presets **30 / 60 / 120 / 300 / 600 s** while retaining visibility of an existing custom value until the user selects a preset.
- Makes active EV preconditioning use the normal primary/active styling instead of deriving blue/red state from temperature, so red is no longer mistaken for a climate fault.
- Adds the package Select platform, regression guards for the refresh selector, stale-timestamp charge-power path and neutral climate styling.
- Bumps package/frontend generation to beta.38 and cache-busts the changed Strategy and compact EV Hero.


## 0.6.0-beta.37 live charge-power hardening candidate

- Fixes the generated Charging status card so an unavailable or non-positive package estimate is shown as **—** instead of the misleading **0 kW** fallback while the vehicle is charging.
- Keeps `battery_charging_rate` excluded from kW presentation because the upstream field is a range-rate value in km/h, not electrical power.
- Makes live charge-power derivation metric-time-aware: Battery SOC and residual-energy values keep their own source timestamps, so a timestamp from one metric is never used to time the other metric's delta.
- Residual-energy deltas remain preferred when they actually advance, but an unchanged/coarsely quantized residual value no longer blocks the SOC × trustworthy-capacity fallback.
- Adds a 0.1 kW minimum defensible estimate threshold so tiny positive calculations cannot be rounded and published as 0.0 kW.
- Expires a previously derived live-power estimate after 30 minutes and exposes source/time/age/freshness provenance on the package-owned Current charge power sensor.
- Applies the same non-positive-value guard to the compact EV Hero and native Dual-Energy Hero.
- Bumps package/frontend generation to beta.37 and cache-busts the changed Strategy and both Hero modules.

## 0.6.0-beta.36 owner Hybrid UI polish candidate

- Keeps the owner-reviewed Hybrid vehicle view split into two semantic sections and renames the German headings to **Fahrdaten & Nutzung** and **Reserven & Verbrauch**, avoiding the previous duplicate-looking Verbrauch labels.
- Shortens the normal Dual-Energy reserve tile from **Tankinhalt geschätzt** to **Tankinhalt** while preserving the underlying estimated-value provenance in the package metric/entity layer.
- Aligns Fuel History visually with Trip/Charge History: refuel litres now use the normal table color and no per-cell ≈ prefix; provenance remains in a subdued footer instead of warning-like cell styling.
- Verifies the Fuel History summary semantics against the backend and labels accumulated post-refuel driving duration as **Fahrzeit** in all 18 frontend languages.
- Retains kilometre reading and before/after fuel level in Refuel History for plausibility checks; no product logic or fuel-history detection semantics are changed.
- Builds on beta.35, where the unreliable vehicle-info powertrain row and the owner-only PHEV charging fixture were already corrected.
- Bumps package/frontend generation to beta.36 and cache-busts the changed Strategy, Fuel History and i18n modules.

## 0.6.0-beta.35 owner charging fixture + vehicle-info cleanup candidate

- Removes the unreliable **Antrieb / powertrain** row from the vehicle-information popup. The underlying compatibility attribute remains available, but the popup no longer shows a misleading dash when Stellantis maintenance metadata omits motorization.
- Completes the owner-only `phev-charging` profile with deterministic charging telemetry instead of leaking the real idle EV values into the Hybrid demo: AC charging type, 7.4 kW current charge power and a future charging end timestamp.
- Keeps production charge-power semantics unchanged: only the package-owned `current_charge_power` metric is ever rendered as kW; upstream charging-rate km/h remains excluded.
- Bumps package/top-level Strategy cache generation to beta.35; unchanged Fuel History/i18n/Hero/Charge modules retain their prior validated content keys.

## 0.6.0-beta.34 compact Hybrid history + reserve polish candidate

- Returns the Dual-Energy **Consumption & reserves** metrics to a compact 2×2 half-width layout after owner visual review, while preserving one dedicated metric card per battery/fuel value.
- Shortens the German/English reserve labels so the half-width cards remain readable without losing the 500-km or estimated-fuel semantics.
- Aligns Fuel History with Trip/Charge History: standard card content spacing, compact unboxed summary metrics, sticky table header, bounded vertical scrolling, thin scrollbars and the provenance hint moved to the subdued footer position.
- Tightens the German Fuel History table labels and explanatory hint for the narrower layout.
- Makes owner-only PHEV Trip/Fuel History fixtures derive their odometer values from the live vehicle mileage instead of unrelated hard-coded 12,000-km demo values; the summary distance and refuel deltas remain deterministic and internally plausible.
- Bumps package/frontend generation to beta.34 and cache-busts the changed Strategy, Fuel History and i18n paths; unchanged Hero/Charge/GPS modules keep their prior validated content keys.

## 0.6.0-beta.33 whole-dashboard PHEV harness + Charge Curve V2 candidate

- Extends the owner-only local PHEV harness from a Dual-Energy Hero fixture to a **whole generated-dashboard** fixture context. Under an owner fixture profile the Strategy now resolves Dual-Energy capabilities and the rendered cards receive the same synthetic context, while Standard mode remains the untouched real BEV dashboard.
- Adds deterministic, privacy-safe owner fixture data for Hybrid Trip History, Fuel History, remaining fuel, rolling 500-km fuel consumption and fallback electric reserve/500-km values when the real owner metric is unavailable. Real BEV charge/history data remains usable inside the fixture.
- Adds a dedicated `phev-fresh` profile alongside the stale profile so the existing 15-minute temperature freshness cue can be accepted visually without weakening its source-timestamp semantics.
- Makes live charge-sample timestamp selection provenance-first: any valid Stellantis payload timestamp outranks Home Assistant receipt/update time; HA timestamps are used only when no upstream source timestamp exists.
- Extends bounded charge-curve samples with residual energy, capacity, derived power and provenance metadata. The curve browser now prefers already-derived battery-side power and uses residual-energy/capacity positioning where available, with the existing SOC/time reconstruction retained as fallback.
- Increases the compact curve timeline from 12 to 24 points to retain more useful shape while keeping the complete raw sample stream in the package Store.
- Bumps package/frontend generation to beta.33 and cache-busts only the changed Charge History module; unchanged Hero/i18n/Strategy modules retain their prior validated content keys.
- This candidate improves local visual acceptance but does not replace real PHEV runtime validation for vehicle/API behavior.

## 0.6.0-beta.32 Strategy bootstrap hardening candidate

- Fixes a Home Assistant dashboard bootstrap race where the package entry point could wait up to 10 seconds for external custom-card dependencies **before** importing/registering `ll-strategy-dashboard-sv-dashboard`. Home Assistant can time out waiting for the Strategy element during the same window.
- Keeps the existing 10-second dependency grace, but moves that wait into `generateDashboard()` after the Strategy custom element is already registered.
- Makes the local owner-only harness module import fail-open and independent of the critical production `packageModules` Promise, so a missing/broken local harness file cannot prevent the normal dashboard Strategy from registering.
- Bumps package/frontend resource generation to beta.32; Hero modules remain on their unchanged beta.31 content keys.

## 0.6.0-beta.31 Hero parity + charging UX candidate

- Keeps the compact EV Hero strictly electric in its driving branch: current-trip **kWh** is again the preferred in-bar driving value, with kWh/100 km only as an electric fallback. Fuel live values remain outside the EV path.
- Aligns compact EV Hero preconditioning with the newer Dual-Energy interaction model: one-tap START/STOP, normalized ON states, a 90-second pending guard, pending START/STOP feedback and duplicate-command blocking while the upstream state catches up.
- Keeps the 15-minute temperature freshness cue as a **recent vehicle-data** signal, not connectivity, and gives both Hero cards the same visible primary-color badge treatment.
- Adds the existing vehicle-information popup action to the generated Dual-Energy Hero.
- Shows the upstream charging end time as an additional secondary detail in the Dual-Energy battery row while charging, alongside current kW when available.
- Creates an explicit local stacking context for the Dual-Energy Hero so transformed vehicle imagery and top controls cannot paint over Home Assistant's sticky dashboard/view navigation while scrolling.
- Fixes the Charging/Range current-power path: upstream `battery_charging_rate` is correctly treated as **km/h**, never mislabeled as kW; package-owned `current_charge_power` remains the only kW value.
- Improves live current-charge-power derivation by sampling both SOC and residual-energy updates and merging same-upstream-timestamp entity fan-out, so a residual-kWh change can produce current power even when whole-percent SOC is unchanged.
- Bumps package/frontend generation to beta.31 and cache-busts both Hero modules plus the changed dashboard Strategy. The published beta.30 tag remains immutable.

## 0.6.0-beta.30 native history + Hero freshness candidate

- Uses the public Stellantis Vehicles `get_vehicle_trips(...)` transport when available (upstream 2026.9.4+) while retaining the existing compatibility fallback for older upstream installations; canonical pagination, deduplication and reconciliation semantics remain SV-owned and unchanged.
- Brings the compact/EV Hero's temperature freshness cue in line with the Dual-Energy Hero: a source timestamp no older than 15 minutes highlights the thermometer plus its badge border/background without claiming continuous vehicle connectivity.
- Cache-busts the changed `vehicle-overview-card.js` module and bumps the package/top-level frontend resource generation to beta.30; unchanged dashboard strategy/i18n and other internal cards keep their prior validated content keys.
- Adds an **owner-only** PHEV Hero test harness under `dev/owner_test_harness/`. It is versioned for reproducible owner QA but is not imported by the production package and is not part of the HACS runtime payload.
- The default owner fixture keeps live EV-side battery/range/temperature/charging/climate data and overlays only synthetic fuel-side values. Dedicated idle, driving and charging profiles override only the state required for that scenario; the stale profile also rewrites source timestamps so freshness behavior can be tested deterministically.
- Explicitly scopes the local fixture to the production Dual-Energy **Hero**. It does not pretend to provide a synthetic PHEV backend for every other generated-dashboard section.
- Bounds oversized canonical charge identifiers before exposing them as a Home Assistant sensor state; the original full charge id remains available in attributes/storage, avoiding the 255-character HA state failure seen on the DS N°4 tester.
- Suppresses ambiguous trip-to-trip SOC-only charge reconstruction for Dual-Energy/PHEV trip pairs. Real observed plugged/charging sessions remain canonical; the BEV SOC fallback stays available for non-fuel vehicles.
- Confirms a newest fuel-level refill jump from the still-elevated live fuel state after the existing 90-second hold and schedules one bounded recheck when needed, so a real terminal 23 % → 100 % refuel is no longer stranded waiting for a later significant Recorder sample.
- Hardens the Dual-Energy/PHEV electric 500-km average: only direct Stellantis trip-energy telemetry is eligible, and the value is withheld unless at least 80% of the latest driving window, 100 km and three trips have trustworthy coverage. BEV rolling-consumption semantics remain unchanged.

## 0.6.0-beta.29 automatic Trip/Charge History reconciliation candidate

- Fixes stale canonical Trip/Charge History after a locally detected completed trip or charging session when notifications already succeeded but no automatic server-history rebuild followed.
- Makes `ServerHistoryManager` listen to the existing package `trip_completed` and `charge_completed` events, matching the notification event path instead of requiring the user to press **Sync server history**.
- Uses one coalesced, cancellable worker per vehicle with bounded delayed attempts at 25 s, +60 s and +120 s so normal Stellantis trip-publication lag can settle without uncontrolled polling.
- Marks the completion-event callbacks with Home Assistant's `@callback` contract so the reconciliation worker is scheduled on the event loop rather than from an executor thread; this fixes the first owner-runtime beta.29 deployment blocker.
- Automatic attempts use the existing incremental history path with its two-hour overlap and stable-id merge; the manual Sync button remains the explicit full-history recovery operation.
- Confirms success only when the completed trip/charge is represented in canonical history, with conservative time/mileage/distance/SOC matching and no locally invented server trip.
- Persists lightweight automatic-reconciliation diagnostics in sync metadata and preserves prior canonical data on failed upstream attempts.
- Adds pure matching tests plus source-contract coverage for event subscription, coalescing, bounded retries, unload cancellation and manual full-sync separation.
- Fixes a real DS N°4 provenance conflict where a canonical server trip could display unchanged server SOC (for example 96 % → 96 %) while inheriting positive local SOC-derived electric energy captured on different live boundaries. Local electric-energy enrichment is now rejected when explicit server SOC endpoints show no decrease.
- Clarifies the Trip History provenance text in all 18 frontend languages: direct server electric energy is preferred, SOC is only a consistency-guarded fallback, and fuel consumption uses server trip telemetry. The French text is updated accordingly.
- Bumps the package candidate to beta.29 and cache-busts only the changed dashboard strategy/i18n path; unchanged internal cards retain beta.28 content keys.
- Does not modify or retag the frozen external `v0.6.0-beta.26` candidate.

## 0.6.0-beta.28 stacked Consumption & reserves layout correction

- Replaces the beta.27 half-width Electric/Fuel reserve cards with four full-width stacked Bubble state cards, matching the established **Consumption & usage** visual grammar.
- Gives remaining battery energy, rolling electric consumption, estimated fuel remaining and rolling fuel consumption their own unambiguous rows instead of nesting 500-km consumption inside a sub-button.
- Removes the beta.27-only reserve-card/sub-button/responsive-layout helpers; desktop and mobile now use the same full-width metric rows.
- Updates the shared 18-language labels for explicit battery/fuel reserve and 500-km electric/fuel consumption wording.
- Bumps package/frontend cache generation to beta.28 because the beta.27 frontend was already served during owner visual QA.
- beta.28 is not yet published externally; the frozen beta.26 DS N°4 prerelease remains unchanged.

## 0.6.0-beta.27 Dual-Energy consumption & reserves candidate

- Adds package-owned **Remaining battery energy** with explicit provenance: direct upstream residual kWh is preferred; otherwise SV Dashboard uses current SOC × the existing trustworthy vehicle-capacity hierarchy and marks the result estimated.
- Adds package-owned **Remaining fuel** in litres from configured per-vehicle tank capacity × current fuel-level percentage, always marked estimated rather than presented as directly measured volume.
- Adds **Trailing fuel consumption (500 km)** from canonical completed-trip fuel litres and distance, including proportional use of the oldest boundary trip and excluding invalid/missing telemetry rather than inferring consumption from tank-level percentage changes.
- Adds a capability-gated **Consumption & reserves** block to the generated Dual-Energy Vehicle view, pairing electric and fuel reserves with their rolling 500-km consumption metrics while removing duplicate raw fuel/rolling-electric cards from the older usage group for Dual-Energy vehicles.
- Deliberately does **not** add synthetic current-trip fuel or live l/100 km from coarse tank percentage. Direct live fuel consumption remains usable only where the upstream vehicle actually exposes a fresh, behaviorally trustworthy field.
- Completes the semantic localisation cleanup from #74: Fuel History help text now documents direct-or-estimated litres in all 18 languages, and French uses neutral `ravitaillement` wording instead of implying a full tank with `plein`.
- Adds focused pure metric and frontend regression coverage and bumps package/frontend cache generation to beta.27.
- Does not modify or retag the frozen external `v0.6.0-beta.26` DS N°4 validation candidate.

## 0.6.0-beta.26 DS N°4 external validation candidate

- Freezes the accepted beta.25 product line for the next real DS N°4 MY2026 PHEV / French validation round instead of asking the external tester to follow a moving `develop` branch.
- Updates the vehicle capability evidence documentation with real cross-generation evidence from the owner ë-C3, current DS N°4 and historical DS4 E-Tense Hybrid 225.
- Explicitly separates mapped field presence from behavioral usability: live-vs-end-of-trip odometer updates, absent-vs-untrusted live fuel consumption, movement signals, optional SOH and unresolved alarm semantics.
- Documents the intended architecture direction: behavioral complexity belongs in a canonical metric/resolver layer, not model-specific frontend branches. This candidate documents that contract; it does not yet introduce a new behavior-profile runtime subsystem.
- Adds a focused beta.26 external test scope covering only the remaining DS N°4 gaps: current Dual-Energy Hero, preconditioning lifecycle, canonical Trip/Fuel/Charge history, French UI, Add Card picker and the read-only Vehicle API Audit.
- Carries the beta.25 notify-provider lifecycle fix unchanged and bumps the package/top-level frontend resource generation to beta.26. Unchanged internal frontend modules retain their existing validated content keys.

## 0.6.0-beta.25 notify-provider lifecycle resilience

- Keeps package-owned recipient switches defined from the user's configured notify targets even while a notify provider temporarily removes its entities during reload.
- Tracks configured notify-entity state changes so recipient-switch availability updates automatically when providers disappear and return, without requiring an SV Dashboard config-entry reload.
- Keeps delivery fail-closed to currently discoverable recipients while preserving the user's persisted opt-in switch state across provider outages.
- Retains the provider-neutral Home Assistant notify-entity contract; no Telegram-specific product logic or formatting is introduced.
- Adds regression coverage for recipient publication and provider-lifecycle availability, and bumps the package/top-level resource generation to beta.25.

## 0.6.0-beta.24 vehicle-audit remaining-field reconciliation

- Extends audit-only alias comparison for verified raw Stellantis mirrors of range, SoC and charging fields while preserving the original raw inventory paths.
- Treats the observed `preconditionning.airConditioning.*` spelling as the raw alias of the existing upstream `preconditioning.airConditioning.*` mapping for audit classification only.
- Recognizes `charging.nextDelayedTime` as already represented by the upstream time entity even though that mapping lives outside the sensor/binary-sensor constants.
- Suppresses known type/service/top-level timestamp metadata from the actionable unmapped-candidate list without removing it from the diagnostic inventory.
- Leaves empty charging schedule data and `stolen.*` evidence unresolved for future natural samples; no new entities or vehicle-specific behavior are introduced.
- Adds focused regression coverage and bumps package/top-level resource generation to beta.24; unchanged frontend modules retain their beta.22 content keys.

## 0.6.0-beta.23 vehicle-audit battery alias reconciliation

- Treats the raw Stellantis status aliases under `energy[].battery.*` as equivalent to the already mapped upstream paths under `energies[].extension.electric.battery.*` when classifying Vehicle API Audit fields.
- Keeps the original raw inventory paths intact for diagnostics while preventing SOH capacity, SOH resistance and battery load capacity from being falsely reported as new unmapped capabilities.
- Adds no new battery-health sensor: Stellantis Vehicles already exposes `battery_health_capacity` and `battery_health_resistance` as percentage entities and `battery_capacity` as kWh.
- Adds focused regression coverage for the alias-normalization contract and bumps the package/top-level resource generation to beta.23; unchanged frontend modules retain their beta.22 content keys.

## 0.6.0-beta.22 vehicle-audit runtime recovery candidate

- Reacquires the currently loaded Stellantis Vehicles client before every read-only Vehicle API Audit instead of preferring a cached server-history client that may belong to a prior upstream config-entry generation.
- Refuses to reuse an upstream client already marked as shutting down, fixing full-audit runs that otherwise reported `HistoricalTripsTransportUnavailable: upstream_client_shutting_down` for every live probe after an upstream reload.
- Adds a browser-local clipboard fallback for Home Assistant origins where `navigator.clipboard` is unavailable (commonly plain HTTP/local-IP access), while keeping the Markdown export transient and non-persistent.
- Aligns the package/frontend resource version at `0.6.0-beta.22`, so the audit environment reports the active package generation and browsers receive the corrected audit card without stale beta.20 caching.
- Adds source-contract regression coverage for live upstream reacquisition, shutdown-client rejection and clipboard fallback.

## 0.6.0-beta.21 notification recipient cutover candidate

- Migrates recipient discovery toward modern Home Assistant `notify.*` entities while retaining legacy `notify.<service>` actions as a compatibility fallback.
- Sends modern notification entities through the canonical `notify.send_message` action, allowing mobile-app and Telegram notify entities to coexist in one explicit recipient fan-out.
- Keeps recipient consent explicit: configuring one or more recipients still creates package-owned recipient switches that default off until the owner enables them.
- Allows the package Test notification to bypass only the global notification master so routing can be accepted before production notifications are enabled; selected recipient switches remain mandatory.
- Reuses one shared recipient-discovery contract in options flow and runtime delivery instead of maintaining service-only discovery in two places.
- Adds regression coverage for entity-first delivery, legacy fallback and pre-cutover test-notification behavior.
- Retains privacy-sanitized per-probe error class, HTTP status when exposed by the upstream exception, and short error text in Vehicle API Audit alert evidence so failed `/alerts` probes remain diagnosable.
- Package version `0.6.0-beta.21`; frontend resource version remains beta.20 because this candidate changes backend/config-flow behavior only.

## 0.6.0-beta.20 notification and wake-up migration candidate

- Hardens vehicle reachability around the newest trustworthy Stellantis `createdAt` / `updatedAt` timestamp already present in the loaded upstream coordinator payload, so fresh telemetry can be proven even when a value such as ambient temperature remains numerically unchanged.
- Explicitly excludes command/action lifecycle timestamps from heartbeat recovery; `accepted` / `forwarded` remote-command states remain insufficient proof that the vehicle returned fresh data.
- Keeps mapped Home Assistant vehicle entities as a startup/reload fallback and chooses the freshest available mapped-data timestamp rather than trusting one temperature entity.
- Replaces the fixed hourly wake-up cadence with a conservative package-owned periodic interval setting: default 60 minutes, configurable from 30 to 360 minutes. Charging wake-up and the one-probe-per-outage path remain separate explicit opt-ins.
- Adds portable Home-zone selection from existing Home Assistant `zone.*` entities, defaulting to `zone.home`, without household-specific helpers.
- Expands the Wake-up view with last wake-up, wake-ups today, selected Home zones, bounded 24-hour wake-up activity, last proven vehicle heartbeat, outage state and last availability probe.
- Sends a truthful charge-start report even when no defensible ETA exists, while omitting the finish time instead of inventing one or dropping the whole notification.
- Adds restart-safe logical de-duplication for completed trip/charge notifications.
- Preserves the first observed charging-OFF boundary through the debounce window and uses that boundary for charge duration/power/reporting instead of extending the charge by the debounce delay.
- Adds a Restore notification defaults action that resets only package-owned Number/Time settings and never enables notification topics, recipients or wake-up switches.
- Extends the read-only Vehicle API Audit with structural Stellantis Alerts endpoint evidence. This does not introduce background alert polling, a second authentication/session stack or a Monitor callback.
- Adds/updates focused regression coverage and the complete 18-language backend/frontend control text for the new notification/wake-up behavior.
- Bumps package and consolidated frontend resource to `0.6.0-beta.20`; only changed Strategy/i18n/audit resources receive beta.20 cache keys while unchanged internal cards retain their previous content keys.
- Runtime acceptance should exercise the normal notification/wake-up contract without adding vehicle-specific special cases; unavailable vehicles are handled by the same generic stale/outage logic.

## 0.6.0-beta.19 server-history retry recovery candidate

- Fixes a live runtime defect where one transient historical `/trips` failure such as `Request timeout` changed server history to `sync_failed` and permanently stopped the only bounded reacquisition worker for the rest of that Home Assistant uptime.
- Classifies retryable read-only transport failures conservatively: timeouts, connection lifecycle failures, HTTP 408/425/429/5xx and the known upstream shutdown handoff may retry; auth/permission and malformed-data failures remain fail-closed.
- Persists the retryability decision alongside server-history state so the existing single bounded-backoff worker can continue after retryable `sync_failed` states without creating duplicate workers.
- Preserves exact VIN binding, local/archive fallback, upstream ownership of authentication/session state and clean unload cancellation.
- Adds transport contract tests for retryable vs permanent failures and the retry-state decision.
- Bumps only the backend package version to `0.6.0-beta.19`; frontend resources remain on their unchanged beta.18 content keys.
- Runtime acceptance must prove `Request timeout → automatic retry → sync_succeeded` without a manual sync button press.

## 0.6.0-beta.18 canonical mileage statistics candidate

- Adds a package-owned **Canonical mileage** distance sensor with Home Assistant `total_increasing` semantics.
- Advances the canonical counter from valid upstream odometer observations while ignoring numeric rollbacks and unavailable/unknown samples; implausibly large live forward jumps are deferred to server-history reconciliation.
- Reconciles the counter against the highest trustworthy canonical server-trip odometer anchor, so missed upstream updates and proven odometer gaps can move the counter forward without inventing trip timestamps, energy or consumption.
- Keeps the raw Stellantis mileage entity untouched for current-state diagnostics/provenance.
- Changes the Statistics view to use Canonical mileage for mileage history and **monthly driven-distance `change`** bars; the raw upstream odometer is no longer used for driven-distance aggregation.
- Fixes the existing label/config mismatch where “Distance driven per month” was actually rendered with `period: "week"`.
- Adds regression coverage for rollback, unavailable values, positive odometer gaps, invalid server rows and the dashboard source contract.
- Adds the Canonical mileage entity name across the full 18-language Home Assistant translation matrix.
- Bumps the package/frontend resource to `0.6.0-beta.18`. Existing malformed Recorder/LTS history is intentionally not rewritten by the integration and requires the one-time supported repair workflow tracked in issue #71.
- Remains a prerelease on `develop`; exact-SHA Home Assistant runtime/LTS acceptance is required before promotion.

All notable user-facing changes to SV Dashboard are recorded here.

## 0.6.0-beta.17 vehicle capability audit candidate

- Adds an opt-in **Vehicle API audit** to the generated System view for onboarding and comparing real Stellantis vehicles without asking testers for ad-hoc raw logs.
- Reuses the already-loaded Stellantis Vehicles authenticated transport in read-only mode; the audit creates no second OAuth/session stack and sends no wake-up, MQTT or vehicle-control command.
- Probes current vehicle/account data, status, maintenance, vehicle extensions such as `onboardCapabilities`, bounded Trips pagination/detail behavior and advertised read-only HAL resources such as telemetry/alerts/collisions/alarms where accessible.
- Generates a flattened current-status path inventory with observed types/counts/enums/freshness plus a comparison against fields already mapped by the loaded upstream integration.
- Sanitizes VIN/vehicle/account identifiers, tokens/secrets, exact GPS coordinates, HAL/picture URLs and known identifiers embedded in strings; samples are bounded before export.
- Adds browser-local **Download JSON** and **Copy Markdown** actions. No public `/config/www` report or persistent audit file is created.
- Keeps the audit card internal to the generated dashboard so the normal Add Card picker still exposes only the two intended public Hero cards.
- Adds the new audit UI to the full 18-language frontend catalog and documents the API/reference/evidence contract.
- Bumps the package and consolidated frontend resource to `0.6.0-beta.17`.
- Remains a prerelease on `develop`; real Home Assistant runtime/API/privacy acceptance is required before promotion.

## 0.6.0-beta.16 browser picker and Dual-Energy label minifix

- Fixes the real Home Assistant Add Card picker regression found during beta.15 owner browser QA: internal Trip, Charge, Charge Curve, GPS and Fuel History components remain registered as custom elements for the generated dashboard but no longer publish `window.customCards` picker metadata.
- Keeps the beta.15 top-level picker cleanup as defense-in-depth for an in-session upgrade from an older frontend that already registered internal cards.
- Shortens the two Dual-Energy Hero range captions to the shared localized **Range** label because the adjacent **Battery** and **Fuel** headings already provide the energy-domain context; this also reduces long-label pressure in languages such as French.
- Adds regression coverage that internal component modules must never publish picker metadata themselves.
- Bumps package and consolidated frontend resource to `0.6.0-beta.16` and cache-busts only the frontend modules changed by this minifix.
- Remains a prerelease on `develop`; `main` stays unchanged until exact-candidate owner browser acceptance is complete.

## 0.6.0-beta.15 DS4 tester-feedback hardening candidate

- Unifies the Dual-Energy Hero into one stacked Battery/Fuel layout at all card widths and keeps both electric and fuel ranges permanently visible.
- Extends the Hero climate control into a guarded, upstream-confirmed START/STOP state machine: START cannot be immediately toggled back, active climate enables STOP only after confirmation, and STOP uses a distinct pending state until the vehicle reports inactive.
- Removes redundant `Charging · Plugged in` wording, keeps live EV efficiency estimates out of the Hero, and only shows live fuel consumption when a fresh upstream `fuel_consumption_instant` value exists.
- Uses the temperature badge as a recent-vehicle-data freshness indicator rather than claiming a persistent Stellantis connection state.
- Applies SOH to the configured nominal traction-battery fallback when no trustworthy upstream capacity exists and adds an optional per-vehicle nominal fuel-tank fallback for fuel-capable vehicles.
- Reworks Hybrid Trip History to the compact six-column primary table, removes redundant motorization details, groups start/end mileage, SOC, electric range, fuel level and fuel range, and keeps absolute kWh/l in expanded details without repeating normalized consumption.
- Adds restart-safe canonical fuel/refuel history with semantic deduplication, stable source timestamps, odometer-at-refuel, direct-or-estimated refill liters with provenance, and a since-last-refuel summary for distance, driving time, average speed and guarded average fuel consumption.
- Hardens charging reconstruction against transient out-of-sequence SOC drops such as `67 → 0 → 68` so rejected samples cannot poison canonical session SOC/energy.
- Keeps only the compact and Dual-Energy Hero cards visible in Home Assistant's Add Card picker while internal Trip/Charge/GPS/Fuel cards remain available to the generated dashboard.
- Completes the tank-capacity translation additions across the full 18-language Home Assistant catalog and fixes the Italian catalog JSON structure.
- Adds and updates regression coverage for the DS4 Hybrid fixture, electric/fuel endpoint detail data, refuel summaries, Hero behavior, capability-driven configuration and beta.15 frontend cache/version contracts.
- Bumps package and consolidated frontend resources to `0.6.0-beta.15`; all changed frontend modules and shared localization dependencies use beta.15 cache keys.
- Remains a prerelease on `develop`; `main` stays unchanged until exact-candidate runtime acceptance is complete.

SV Dashboard uses semantic package versions. `develop` is the integration/acceptance branch; `main` represents the last explicitly accepted publishable state.

## 0.6.0-beta.14 server-history lifecycle candidate

- Adds the SV-owned historical `/trips` transport on top of the already loaded Stellantis Vehicles authenticated client/session instead of relying on a missing upstream history method or introducing a second auth stack.
- Makes upstream vehicle resolution resilient to Home Assistant startup ordering with strict VIN matching, loaded-runtime preference and bounded background reacquisition while local history remains available as fallback.
- Rejects upstream runtime objects already marked `_shutting_down` so SV Dashboard does not bind to stale clients during Stellantis Vehicles reload/unload.
- Adds a temporary, narrowly scoped compatibility recovery for stranded closed upstream HTTP sessions/connectors: an already-dead session reference can be cleared so upstream recreates its own session, connector-only closure uses upstream cleanup, and explicit closed-session/connector failures get at most one request retry.
- Preserves upstream ownership of OAuth, credentials and the long-lived HTTP session; SV Dashboard does not create a parallel Stellantis authentication/session stack.
- Adds focused Python transport/runtime-resolution contract tests and executes the history transport contract suite in the normal Validate workflow.
- Keeps the frontend module content keys from beta.13/beta.12/beta.10/beta.7 because this candidate changes backend/history lifecycle code only; the package version itself advances to `0.6.0-beta.14` for an immutable HACS/runtime candidate.
- Remains a prerelease on `develop`; `main` stays unchanged until exact beta.14 runtime acceptance is complete.

## 0.6.0-beta.13 trip-history EV cleanup and energy recovery

- Hides the redundant **Powertrain / Antrieb** column for single-energy vehicles; pure EV and thermic trip tables no longer repeat the already-known vehicle powertrain on every row.
- Keeps per-trip **EV / Hybrid / ICE** classification in the Dual-Energy/Hybrid trip table, where the distinction is meaningful.
- Restores missing electric **kWh** and **kWh/100 km** in canonical trip history when Stellantis server history omits electric energy but SV Dashboard has a strongly matched, positive locally observed SOC/capacity-derived trip result.
- Never overwrites real server electric telemetry and never invents energy from missing, unchanged or zero local SOC-derived values.
- Recomputes kWh/100 km from the canonical server distance after a successful local-energy enrichment and records the local provenance.
- Adds regression coverage for both capability-gated powertrain display and conservative electric-energy enrichment.
- Cache-busts the changed Trip History card and bumps the package/frontend resource to `0.6.0-beta.13`; unchanged beta.12/beta.10/beta.7 frontend modules retain their existing content keys.
- Remains a prerelease on `develop`; `main` stays unchanged pending explicit acceptance.

## 0.6.0-beta.12 Hybrid dashboard integration and tester-feedback minifix

- Makes the generated Vehicle/LIVE Hero capability-driven: vehicles exposing both electric and fuel data now use the native **Dual-Energy Hero** automatically, while EV/thermic-only vehicles retain the compact universal Hero.
- Keeps the Dual-Energy Hero independently addable to any Home Assistant dashboard; clicking its vehicle picture continues to open the generated SV vehicle dashboard.
- Clarifies Hero preconditioning as a guarded **START-only** convenience action. The inactive icon is neutral, a pending START is visualized, duplicate START presses are blocked for 90 seconds while upstream state catches up, and the actual mapped preconditioning state drives the active styling. Explicit START/STOP controls remain in the generated dashboard Quick Actions.
- Simplifies the main Hybrid trip-history table to `Date | Duration | Distance | Avg. km/h | kWh/100 km | l/100 km`; absolute kWh, trip type, SOC, mileage, fuel level/range/litres and maximum speed remain in expandable details.
- Adds canonical charge-session mileage to expanded Charging History details where available and removes redundant empty reconstructed charge-duration/type rows already explained by the reconstruction hint.
- Applies the reviewed French package-entity wording for current-trip energy and SV-recorded trip/charge results while retaining the semantically correct `Puissance de recharge actuelle` for current charge power.
- Adds an anonymized real DS4 Hybrid two-trip fixture to regression coverage, including a fuel-using trip with unchanged electric SOC so the parser/UI cannot silently invent electric energy.
- Bumps package and top-level frontend resources to `0.6.0-beta.12` for clean external HACS validation in issue #2.
- Remains a prerelease on `develop`; `main` stays unchanged until the DS4 Hybrid/French beta acceptance is complete.

## 0.6.0-beta.11 HACS update-channel verification minifix

- Bumps the package and top-level Home Assistant frontend resource version to `0.6.0-beta.11` to create a clean beta update event for external validation in #2/#41.
- Documents that HACS beta testers must enable the per-repository **Pre-release** switch so HACS resolves the semantic `v0.6.0-beta.N` prerelease tag instead of falling back to a `develop` commit SHA.
- Records the HACS 2.0.x external release-link 404 as an upstream URL-construction limitation (`/releases/<tag>` instead of GitHub's `/releases/tag/<tag>`); SV Dashboard does not publish a fake stable release or malformed tag as a workaround.
- Keeps all beta.10 Hybrid, Hero, entity and translation behavior unchanged; unchanged internal frontend modules deliberately retain their validated beta.10/beta.7 cache keys.
- Remains a prerelease on `develop`; `main` stays unchanged until the DS4 Hybrid/French beta acceptance is complete.

## 0.6.0-beta.10 Hybrid/i18n external validation candidate

- Localized the package-owned Dashboard status entity through the normal Home Assistant 18-language translation contract.
- Applied the DS4 tester's reviewed French entity wording, including clarified current-trip energy and SV-local trip/charge result semantics.
- Moved the owner-approved German Dual-Energy wording (`Kraftstoff`, `Kraftstoffreichweite`, `Verbraucht`) into the canonical frontend source catalog rather than another runtime patch layer.
- Carries the public compact-vs-Dual-Energy card-picker naming cleanup already merged on `develop`.
- Refreshed README, dashboard/features, localisation, capability and vehicle-card documentation and added DE/EN/FR Dual-Energy Hero examples.
- Documents native More Info/history interactions and the Hybrid Idle/Driving/Charging data contract.
- Explicitly distinguishes battery-side SOC/time estimates from EVSE/grid meter readings.
- Documents how testers/users can share alternative Lovelace/YAML layouts plus screenshots as concrete feature-design input.
- Cache-busts the changed shared i18n runtime and every consuming frontend module so beta upgrades cannot retain stale beta.7/beta.9 translation code.
- Remains a prerelease on `develop`; promotion to `main` waits for the real DS4 Hybrid/French external test in issue #2.

## 0.6.0-beta.9 native Hero interactions and i18n audit

- Replaced the temporary YAML/button-card interaction prototype with native Lit controls inside the package-owned Dual-Energy Hero; no nested custom cards are introduced by the Hero itself.
- Made vehicle temperature, battery/fuel percentages, and the currently displayed range/trip-energy/charge-power/fuel-consumption metric open Home Assistant's native More Info/history dialog.
- Made the vehicle image navigate to the generated vehicle dashboard via the published `dashboard_url_path` while preserving the large owner-approved Hero presentation.
- Kept Battery and Fuel on the native symmetric two-column grid rather than carrying prototype pixel-offset workarounds into product code.
- Audited the card localisation path: automatic HA locale and optional explicit card language share the same context, the editor fallback no longer hard-codes English `Vehicle N`, and the climate control reuses the existing translated dashboard `climate` label instead of hard-coded `AC` accessibility text.
- Strengthened frontend localisation regression coverage across the existing 18-language catalog contract and applied the two reviewed French terminology corrections from external tester PR #20.
- Bumped the package/frontend resource to beta.9 and cache-busted only the changed Dual-Energy Hero module; unchanged package modules remain pinned to their existing beta.7 content URLs.

## 0.6.0-beta.8 owner Hero polish

- Removed the redundant visible `AC` caption below the climate icon while keeping the existing mapped preconditioning control and accessibility label intact.
- Enlarged the vehicle image another step across the responsive Hero layouts without changing the Battery/Fuel grid or state logic.
- Preserved the beta.7 Idle / Driving / Charging data contract unchanged; functional runtime acceptance of those states remains pending.
- Bumped the package frontend resource to beta.8 and cache-busted the changed Dual-Energy Hero asset while leaving unchanged beta.7 modules/dependencies pinned to their existing content URLs.

## 0.6.0-beta.7 dynamic Dual-Energy hero

- Enlarged the vehicle hero and reduced unused whitespace in the wide Battery/Fuel overview.
- Added mapped preconditioning/AC control at the top-left and live vehicle temperature at the top-right.
- Battery presentation is state-driven: green EV range while idle, blue current-trip energy in kWh while driving, and a blue pulsing charge-power view while charging.
- The driving hero deliberately uses current-trip energy, not a synthesized kWh/100 km value.
- Hybrid Fuel can show current upstream l/100 km while driving only when that value was refreshed during the current drive; otherwise Fuel range remains visible.
- Preserved neutral missing-Fuel values for EV owner QA and extended all 18 frontend languages for the new hero labels.

## 0.6.0-beta.6 owner visual QA

- Fixed dual-energy hero clipping when Home Assistant placed the card in a narrow grid cell.
- The card now requests the native 12-column wide grid size and responds to its own container width instead of the browser viewport.
- EV owner acceptance keeps the fuel side visible with neutral missing values rather than hiding or fabricating telemetry.
- Enlarged the vehicle presentation and added neutral battery/fuel percentage fill bars.

## 0.6.0-beta.5 candidate hardening

- Removed the browser-time `unpkg.com` dependency; Lit is pinned and bundled locally with its license notice.
- Added stable VIN-backed ConfigEntry identity/recovery and a powertrain fallback override that is available only when automatic detection remains unknown.
- Added live `kWh/100 km` trip consumption, Hybrid/Fuel-aware local fallback history and fuel telemetry in trip notifications.
- Centralized the new Hybrid/Fuel card strings into the shared 18-language frontend catalogs.
- Hardened refuelling detection against single-sample fuel-level spikes and made charge-power formatting locale-aware.
- Renamed remaining internal `Ec3...` implementation classes to neutral `Sv...` names without changing public entity identity.

## Unreleased — 0.6.0-beta.1 migration line

### Migration

- Created SV Dashboard as the successor to the former e-C3 Dashboard project.
- Introduced the new Home Assistant domain `sv_dashboard` and component path `custom_components/sv_dashboard/`.
- Migrated the validated predecessor `develop` source baseline from exact SHA `0a2873611d92a36eca4c41d165ea1fc1462caa50`.
- Replaced active product/runtime identifiers with SV Dashboard naming rather than carrying the old integration domain forward.
- Moved active migration, DS4 beta, notification QA, LTS and backlog tracking into the new SV Dashboard repository.

### Added / expanded

- Multi-brand vehicle naming and multi-vehicle behavior.
- Capability-based handling for electric, hybrid and combustion vehicles, with defensive hydrogen/unknown handling.
- Vehicle-specific battery-capacity/residual resolver with no generic fixed e-C3 capacity.
- 18-language Home Assistant, frontend and backend message matrix:
  `de`, `en`, `fr`, `it`, `es`, `pt`, `nl`, `da`, `nb`, `sv`, `fi`, `pl`, `cs`, `sk`, `hu`, `ro`, `sl`, `hr`.
- Structural CI checks for Home Assistant translation keys/placeholders, frontend catalogs, backend messages and locale fallbacks.
- New repository description/topics and HACS metadata required for repository validation.
- GPL-3.0-or-later licensing and explicit trademark/affiliation notice.
- Generalized vehicle capability documentation and explicit tested/beta/expected compatibility status.

### Documentation

- Rebuilt README for SV Dashboard, the new `sv_dashboard` domain and the migration/beta state.
- Updated installation, architecture, entity catalog, dashboard features, localisation, notification/wake-up, vehicle-card, release and branch workflow documentation.
- Retained anonymized screenshots as UI examples.
- Kept predecessor e-C3 observations only where they are useful as clearly labelled historical/reference vehicle evidence.

### Validation status

- Source/frontend test suite migrated and passing on the SV code line.
- 97 predecessor regression tests migrated; additional HA translation-structure coverage added during migration.
- Hassfest passing on validated migration commits.
- HACS repository validation passing after repository metadata/license setup.
- Owner live e-C3 regression on the new SV integration is still pending.
- DS4 Hybrid/French external beta is still pending in issue #2.
- Notification real-event QA continues in issue #3.
- Mileage/LTS investigation continues in issue #4.

No stable SV Dashboard release has been promoted to `main` yet.

## Historical predecessor baseline — e-C3 Dashboard 0.5.53 (2026-08-30)

The migration source inherited the predecessor project's mature feature set, including:

- generated Vehicle, Charging, Statistics, Trips, GPS, Wake-up, Notifications and System views;
- reusable vehicle overview/LIVE hero card;
- canonical Stellantis trip/charge/GPS history and data-quality handling;
- package-owned notification thresholds, quiet hours and recipient controls;
- manual history synchronization, wake-up and notification-test actions;
- long-term-statistics presentation and trailing consumption metrics;
- a single package-owned frontend resource model;
- restart-safe local history/notification state;
- multi-entry config-entry mapping without household-specific VIN/entity IDs.

Historical development detail remains available in the predecessor repository/Git history. New work is tracked only in `CaneTLOTW/sv_dashboard`.
