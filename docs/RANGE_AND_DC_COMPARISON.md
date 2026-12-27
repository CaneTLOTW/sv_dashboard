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
