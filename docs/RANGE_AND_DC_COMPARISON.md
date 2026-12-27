# Evidence and calibration contract (CaneTLOTW/sv_dashboard#146)

Normal users do not need the owner's supplemental trip measurements. The
existing initial authenticated history import retrieves the available pages,
then incremental reconciliation after completed local trips/charges maintains
the per-entry canonical archive. It cannot retrieve history the provider no
longer exposes. Local SV trip evidence may fill missing fields only under the
existing match/quality rules. For absent server energy, the existing
`_server_soc_capacity_energy` helper requires high-confidence valid boundaries,
a qualifying historical Recorder capacity sample and SOC change of at least
two points; local evidence still wins. The current vehicle capacity is not
retrospective evidence. Estimated energy increases monthly coverage and
estimated-energy share; it remains excluded from measured-only metrics.

Mapped vehicle temperature is read from existing HA Recorder history (up to
90 days requested, actual retention can be shorter). Per-trip summaries
preserve observed time-weighted coverage across Recorder purge. Missing or
sparse temperature is not fabricated; current temperature is not retrospectively
assigned. At least half the trip duration must be covered by actual observations.
Initial users with some qualified energy trips but inadequate temperature or
held-out distance use an explicit scenario, with a manual reference temperature
where necessary. With no valid energy trips, the model is unavailable. Fitted
requires 20 temperature-matched trips/300 km/8°C spread, 5 tested days/200 km
and >=5% lower distance-weighted day-sum error than earlier-days mean. Priors
are assumptions, not measured vehicle data. All fit and day-sum evaluation is
in the existing executor. At >=80 km/h with <100 km of fast evidence, results
are extrapolations. Local-day grouping follows HA's timezone. A correction
from an actually observed charging session may affect only calibration; raw
trip rows and monthly statistics retain their ordinary canonical provenance.

For users without compatible paginated server history (e.g. SSDP last-trip-only),
existing local trip capture is available where mapped entities support it, but
the current server-calibration lifecycle is not a verified source for those
vehicles. The planning card now accepts a separately labelled archive model or qualified
local-only scenario without claiming live server readiness. Local rows need
consistent odometer/duration, recorded API or configured event capacity, a
corroborated positive SOC/capacity energy and fresh explicit boundary observations;
overlapping composites are rejected. Local-only is deliberately scenario-only
until runtime acceptance on these vehicles. Neither source is mixed with the
other. No fake server readiness or import of owner-specific data.
No weather lookup, new upstream vehicle requests, new view or Lovelace resource.
DC comparison uses existing Recorder/archived observations; no retrospective
curve if only a total or inferred parking window exists. Battery-side estimates
are not charger measurements or battery temperature.

Private real-history validation occurs only on the owner HA installation,
after backup and approval; public tests use synthetic fixtures.


## Dashboard and acceptance

The existing range card shows a mixed-speed estimate to the selected reserve,
three average-speed presets, the separate reported vehicle range (different
reserve assumptions), the scenario/model status and evidence coverage. Archive
and local-only scenarios are identified explicitly. The existing charge-history
browser enables comparison only when two or more eligible completed DC sessions
exist; up to three sessions, common observed SOC interval, battery-side estimated
power and interpolated interval time. Existing single-session and active charging
views remain available; the generated dual-energy dashboard disables comparison.

Acceptance: validate with synthetic fixtures first, then on the owner's existing
HA archive after an explicit deployment approval and backup. Confirm that trips
with no qualified capacity or temperature are not silently backfilled; check
one vehicle with partial local data, one older archive, and a vehicle with a
valid fitted model. Check narrow screens, keyboard selection and light/dark
appearance. Verify the existing single-session curve, AC and hybrid views, and
that history counts and raw observations are not changed by calibration. No
private trip records or telemetry should be uploaded to the public repository.


## Local statistics persistence (beta.34)

The per-entry `sv_dashboard_<slug>_evidence_archive.sqlite3` remains the only
SQLite file. Its existing immutable evidence table receives compact
`statistics_trip` and `statistics_charge` facts. A schema-1 cohort pointer in
the metadata table references the exact SHA256 revisions and is updated in the
same transaction as the facts. Repeated rebuilds deduplicate unchanged
inputs; revised facts retain their previous revisions. Raw server trip and
charge curve Stores remain authoritative and are not rewritten from facts.
Facts contain only private hashed identities, UTC boundaries, distance,
energy/provenance, SOC, capacity and qualified temperature association;
charge facts are only the observed boundaries needed for calibration. No
GPS, VIN, authentication, settings or raw API payload are copied.

Both normal and fallback calculation read already-recorded HA temperatures
and historical capacity from the existing mapped entity's journal over the
relevant time bounds, with unit, digest and timestamp checks. A same-time
conflict is unknown. The existing 14-day prior-capacity and 15-minute
temperature coverage rules remain; current temperature/capacity is never
backdated. The existing recorder read remains a complementary source.

The canonical server archive wins. If no canonical/raw rows are present,
the latest committed compact server cohort can supply explicitly archive-
labelled monthly statistics and range calculations; it cannot assert live
server readiness or restore raw trip details. A known-invalid authoritative
cohort supersedes the pointer rather than resurrecting an earlier model.
Local-only scenarios remain separate, qualifying retained unambiguous
journal rows and current local rows without counting overlapping trips
twice. Ambiguous old revisions are omitted, not guessed. Local-only data
does not qualify a fitted model. The same SQLite online backup captures
facts and pointer, and the immutable evidence preservation receipt covers
all new facts. The prior Store files and existing backup/rollback obligations
remain unchanged. The archive is per vehicle; missing or failed optional
journal reads/writes must not block existing server history. Runtime checks
must establish actual archive counts, digest integrity and new-statistics
readback, not merely a successful frontend load.


## Operator-selected trip recovery compatibility (beta.35)

The deployed beta.26 recovery commit 383b16e16f8775934f93e73e6a7fe50994f17048
used immutable `operator_local_trip_recovery` records in the existing evidence
journal. Keep that read path when updating from the deployed branch. Read
selected originals with a read-only SQLite connection, matching digest and ID,
rejecting conflicting revisions. These observations participate only in the
existing uniquely corroborated odometer-gap resolver, not in general server
field backfill. A valid live record with the same ID wins. Rebuild after loading
the recovery evidence even when raw server rows have not changed, including
offline startup. When the server later supplies the corresponding real trip,
the derived gap is no longer counted. Monthly consumption, range and compact
statistics snapshots use the same resulting cohort; no duplicate observations
or invented server IDs. A failed read is exposed and must not overwrite the
previous committed server-statistics cohort. Original evidence and raw server
archives remain immutable. The existing offline import utility is retained
for compatibility; normal installation does not invoke it.

Runtime acceptance: read the aggregate `operator_trip_recovery_status`,
`operator_trip_recovery_count`, `recovered_local_count` and the privately
verified prior restored journeys. Compare against the original archived
evidence and the new cohort; a later corroborating real server trip can
replace a derived gap without changing physical totals. No test import,
forced sync, or private trip data in GitHub. See #134/#146.
