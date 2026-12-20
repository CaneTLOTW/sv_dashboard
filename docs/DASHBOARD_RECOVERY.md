# Dashboard registration and recovery

## Scope and evidence

[CaneTLOTW/sv_dashboard#142](https://github.com/CaneTLOTW/sv_dashboard/issues/142)
reports two working vehicle integrations but only one registered dashboard. The
second entry still reports a saved dashboard URL, while its direct route returns
404 and it is absent from Home Assistant's Settings → Dashboards. Those findings
identify a registration problem. They do not establish an upstream vehicle,
authentication, subscription or frontend-card data failure.

Two source defects existed before `0.7.3-beta.30`:

1. A persisted `handled` onboarding marker was treated as proof that the
   dashboard still existed. Its URL was returned without checking the catalog,
   runtime dashboard object or panel.
2. Creation and metadata updates constructed independent `DashboardsCollection`
   instances. Each instance could load an older catalog and schedule a delayed
   replacement of the complete catalog. A second vehicle, or a later native
   dashboard edit, could therefore discard another instance's changes. Runtime
   panels could remain until a restart, hiding the persistence failure.

Offline behavior tests reproduce both mechanisms. The original reporter's
historical write sequence is not available, so the lost-update mechanism is a
plausible explanation for that incident, not a proven incident timeline.

## One native catalog owner

All SV catalog mutations use the existing collection owned by Home Assistant's
Lovelace integration. SV never creates an additional catalog writer and never
reloads the native collection to discard pending changes. Core's existing
listeners create/update the runtime dashboard and sidebar panel.

Core does not expose a public collection getter. The narrow compatibility adapter
finds the bound owner of the registered `lovelace/dashboards/list` handler and
checks both the `DashboardsCollectionWebSocket` owner and its
`DashboardsCollection` type. It does not invoke the WebSocket handler or create a
connection. If this contract changes, SV logs the missing adapter and makes no
catalog mutation. There is deliberately no fallback to another collection.

The contract was source-reviewed against Core 2026.5.0 (the supported minimum),
2026.10.4 and 2026.12.2. This is a Core-internal compatibility dependency, not a
new public Home Assistant API. Primary references:

- [Core 2026.5.0 Lovelace setup](https://github.com/home-assistant/core/blob/2026.5.0/homeassistant/components/lovelace/__init__.py)
- [Core 2026.12.2 Lovelace setup](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/lovelace/__init__.py)
- [Dashboard collection, WebSocket owner and payload storage](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/lovelace/dashboard.py)
- [Collection IDs, mutations and delayed persistence](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/helpers/collection.py)
- [Storage behavior](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/helpers/storage.py)

An SV-wide asynchronous lock serializes setup and metadata changes across
vehicles. The shared native collection also keeps native UI edits in the same
catalog; a lock around separate SV collection instances would not solve that
problem.

## Ownership and preservation rules

The existing per-entry onboarding marker remains at schema version 1. Additive
`dashboard_id` and `metadata` fields remember the storage identity and the title,
icon, sidebar visibility and administrator restriction. A marker containing only
`reason=existing_strategy` records adoption of a user-managed page and grants no
permission to recreate or rename it.

For a package-owned URL:

- Reconcile the native catalog, runtime dashboard object and frontend panel.
  Recover the same URL; do not generate a new suffix for an existing owner.
- Check the separate dashboard payload before recreating a missing catalog
  entry. Preserve surviving strategy options and custom views. A missing catalog
  entry is not evidence that the payload was deleted.
- Initialize the strategy only when Core reports a genuinely absent payload.
  Read errors, recovery mode, invalid paths, foreign strategies, another vehicle
  target, occupied routes and storage-ID conflicts stop automatic recovery.
- Retain the canonical strategy target. The legacy `sv-dashboard` strategy can
  be renamed to `custom:sv-dashboard` only for the same entry, keeping its other
  fields. User-taken-over dashboards with static views are preserved and are not
  automatically renamed or converted back to a strategy.
- Preserve existing native visibility flags or the remembered snapshot. If an
  older marker has no snapshot and its entire catalog entry has disappeared,
  recover with `require_admin=true` because its old restriction is unknown.
  The operator can then explicitly adjust access in Settings → Dashboards.
  Initial creation of a new SV dashboard retains `require_admin=false`.
- Persist ownership before initializing a new payload so an interrupted setup
  can resume at the same route. This is not a transaction across Core stores:
  Core retains its normal delayed catalog and payload-save behavior.
- Do not remove a live panel to force registration if it exists without a
  native catalog item. Log the inconsistency for investigation/reload instead.

No vehicle observations, history archives, configuration-entry identity, remote
authorization or scheduling policy are changed by this recovery code.

## Immediate UI workaround before an accepted fix is published

For a reporter who needs a usable page now, a **new temporary dashboard at a
never-used URL** can use the existing SV entry. This is source-verified guidance,
not evidence that the reporter has performed it.

Do not use the missing original URL in Home Assistant's **New dashboard from
scratch** dialog: the frontend writes a new default configuration after creating
the catalog entry. If an old payload survives under the same generated storage
ID, that action can replace it before it is opened.

This behavior is explicit in the
[pinned frontend's creation dialog](https://github.com/home-assistant/frontend/blob/20261125.5/src/panels/config/dashboard/dialog-new-dashboard.ts)
and its
[create-then-save dashboard handler](https://github.com/home-assistant/frontend/blob/20261125.5/src/panels/config/lovelace/dashboards/ha-config-lovelace-dashboards.ts).

1. In Settings → Dashboards, add a new dashboard from scratch. Choose a clearly
   new title and an address that has never been used, such as
   `car-recovery-20261220`. Leave the original missing address alone.
2. Open that new empty dashboard, choose Edit dashboard, then the menu's Raw
   configuration editor. Replace only this new dashboard's configuration with:

   ```yaml
   strategy:
     type: custom:sv-dashboard
     entry_id: YOUR_EXISTING_SV_ENTRY_ID
   ```

3. Use the same SV `entry_id` already configured on the affected vehicle's
   overview card. Open `/car-recovery-20261220/vehicle`.
4. If the existing standalone overview card should open this temporary page,
   add `navigation_path: /car-recovery-20261220/vehicle` to that card. Keep its
   `entry_id` unchanged. Remove the temporary override after the original route
   is recovered and verified.

This does not require deleting/recreating the integration, reauthentication or
editing `.storage`. The temporary dashboard is user-managed and can later be
removed through the native dashboard UI after the original page works again.

## Validation and release boundary

`tests/dashboard_recovery_test.py` imports the production module and models the
relevant HA boundary: the native collection, per-instance delayed catalog
writes, separate payload storage, Core listener behavior and restart. It covers
multiple sequential/concurrent vehicles, native UI edits, missing registration
layers, custom layouts, ownership conflicts, visibility, adapter failures,
legacy strategy migration and partial setup recovery.

These are offline behavior tests. They do not replace exact-candidate runtime
acceptance on Home Assistant. Before publication, record the candidate SHA and
verify native dashboard listings, direct `/vehicle` URLs, overview navigation,
sidebar/admin visibility and persistence after an ordinary Core restart. Check
both vehicles where a two-vehicle runtime is available and preserve unrelated
dashboard configurations. Do not induce the bug by deleting live storage files.
The existing affected reporter case remains the final confirmation of recovery.

Keep the source issue open until that result is known. A newly prepared candidate
does not silently replace an already pinned installation runbook or prove that
the reporter's installed version has changed.
