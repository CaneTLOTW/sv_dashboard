# Public charging session evidence (candidate contract v1)

This additive contract is available on the charge history sensor's existing
`charges` rows, only when canonical history is ready. It is not a new
Stellantis endpoint and does not expose a private Store. Consumers must
feature-detect `session_evidence_schema: 1`.

Each row retains all existing fields and adds `session_evidence`:
- `schema`: 1.
- `canonical_id`: existing canonical row ID; may change on reconciliation.
- `source_key`: opaque SHA-256 key for retained live source ID (or reconstructed
  parking trip pair), when available. Not a guaranteed immutable visit ID,
  not a deduplication instruction, and not a vehicle identifier.
- `start_mileage_km`, `parking_mileage_km`: source values or null.
- `location.zone_entity_ids`: matches against **currently configured** HA
  geofences, including overlap, with no latitude/longitude in this projection.
- `location.source`: known provenance or null.
- `location.observed_at`: actual retained HA state update timestamp or null;
  `timestamp_kind: ha_state_update` explicitly does not mean a GNSS fix.
- `location.accuracy_m`: optional source accuracy or null.
- `location.zone_evaluation: current_geofences`, `quality: hint|unavailable`.

Missing/old timestamps, multiple zone matches, moved zone boundaries and stale
tracker values mean the location is a candidate, not confirmed charging
location. A current geofence match is not proof of historical zone membership.
Do not infer a public visit from an empty list. No raw coordinates, tokens,
raw source IDs or private payload are added to the entity. The existing public
charge sensor already excludes its large attributes from Recorder. No private
Store schema change is required. Future live location capture includes an HA
observation timestamp and optional accuracy; old stored positions remain
unchanged.

The history sensor also exposes `server_history_updated_at` from the last
successful server sync, distinct from HA entity publication time.

Feature branch based on 0.7.3-beta.25 (1659a7d). This is an unmerged candidate,
not a new release. Run standalone tests plus SV suite and compatibility review;
version/release and production deployment require the separate SV release
workflow and operator approval. Do not copy beta.25 code over an older live SV
installation as part of a SLEIPNIR-only deployment.
