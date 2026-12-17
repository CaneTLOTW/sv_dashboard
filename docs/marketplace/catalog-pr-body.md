# Prepared catalog request: add CaneTLOTW/sv_dashboard

**Preparation only — not submitted.** This draft accompanies `catalog-integration.patch`. The implementation Candidate must still pass the publication gates in [Marketplace distribution](../MARKETPLACE_DISTRIBUTION.md). Do not submit while any template requirement below remains unresolved.

## Proposed description

Add [SV Dashboard](https://github.com/CaneTLOTW/sv_dashboard) to the integration catalog. It generates capability-aware vehicle dashboards from the entities provided by Stellantis Vehicles, with vehicle, charging, trip, GPS and diagnostic views. The repository packages one custom integration (`sv_dashboard`) including its frontend, 18 translations and brand images. It does not replace a core integration.

The proposed catalog diff adds exactly one sorted entry to `integration`. It changes no other project.

## Checklist

- [x] Publishing requirements reviewed against the current Marketplace contributor documentation and the catalog template.
- [x] HACS action added to the repository with category `integration` and no ignored checks.
- [x] Hassfest action added to the repository.
- [ ] HACS and Hassfest pass for the exact publication Candidate; attach the corresponding successful run links below.
- [ ] The action links below have been updated to that Candidate's runs.
- [ ] A full GitHub release was created from the accepted commit after those validation actions passed.

## Links and remaining publication evidence

- Repository: https://github.com/CaneTLOTW/sv_dashboard
- Existing stable release: https://github.com/CaneTLOTW/sv_dashboard/releases/tag/v0.7.2
- Existing baseline validation: https://github.com/CaneTLOTW/sv_dashboard/actions/runs/50019651680 (`5183b3e661e3c33bcaf1f93a22c3828a08974197`; predates this preparation's code changes).
- **Submission release:** pending exact accepted release after this preparation's validation; replace this line with its immutable release URL.
- **Successful HACS action without `ignore`:** pending exact publication Candidate run URL.
- **Successful Hassfest action:** pending exact publication Candidate run URL.

The existing release and baseline run are context only. They do not complete the unchecked requirements for a later Candidate. The publisher must transfer the completed description, checklist and final immutable links into the current upstream template at submission time, and remove these preparation notes. Do not request individual reviewers.

Prepared from `hacs/default` commit `01c42f0df68f6a3660e3fea8cdeec6ad5079ef8a`; template blob `c5e79abad9532f14f91adcff76dd7cc3cc81af8d`. Catalog metadata and patch digest are recorded in [catalog-request.json](catalog-request.json).
