# Release checklist

This checklist complements `BRANCH_AND_DEPLOYMENT_WORKFLOW.md`. The exact validated commit is the release unit.

## 1. Branch health

Before starting or closing release work:

- [ ] after the first accepted promotion, the GitHub default branch is `main`;
- [ ] implementation/documentation changes are on `develop`;
- [ ] `main` is an ancestor of `develop`;
- [ ] there are no independent main-only feature/fix commits;
- [ ] no force-push, squash, rebase or cherry-pick is planned between acceptance and stable promotion.

At a stable promotion boundary, `main` and `develop` should point to the same exact accepted SHA.

Using `main` as the default is this repository's release policy, not a general Marketplace requirement. Catalog preparation must not trigger promotion of an unaccepted Candidate.

## 2. Version/cache coherence

For a runtime release:

- [ ] `custom_components/sv_dashboard/manifest.json` has the intended package version;
- [ ] `FRONTEND_VERSION` matches the intended frontend/cache version;
- [ ] every internal `?v=` frontend import uses the same version when frontend code changed;
- [ ] unchanged internal frontend modules may retain their existing cache key when only the package/top-level resource version changes;
- [ ] the shared Marketplace/HACS `hacs.json` metadata and minimum Home Assistant requirement remain correct;
- [ ] no changed frontend is shipped under a cache key that was already served for different code.

Documentation-only cleanup does not require a package version bump when no runtime/browser asset changes.

### Marketplace / HACS beta channel

For prerelease validation:

- [ ] freeze one exact validated `develop` SHA and tag that SHA; do not point an external tester at a moving branch;
- [ ] the GitHub release is explicitly marked **prerelease**; do not publish a beta as a stable release merely to influence Marketplace/HACS;
- [ ] beta testers enable the Marketplace or legacy HACS per-repository **Pre-release** switch before testing update discovery;
- [ ] after a Marketplace/HACS refresh, the update entity advertises the intended semantic prerelease tag rather than a `develop` commit SHA;
- [ ] the tester records the displayed installed/available versions and, when relevant, a screenshot of the Home Assistant update notification;
- [ ] a HACS-generated external release-link 404 is tracked separately from package/runtime health; HACS 2.0.x currently constructs that link without GitHub's required `/tag/` segment (see #41).

Before the first stable release, verify the repository default branch is `main` so unaccepted `develop` commits cannot be mistaken for the stable update channel. Stable tags/releases must come from the accepted `main` SHA; prerelease tags may come from an exact validated `develop` candidate used for external acceptance.

## 3. Repository validation

The exact `develop` Candidate must pass the repository gates:

- [ ] Python compile checks;
- [ ] JavaScript syntax checks;
- [ ] Node regression suite;
- [ ] JSON validation;
- [ ] `python3 scripts/check_marketplace_distribution.py` confirms the standard source-archive package layout, required assets and version agreement;
- [ ] `python3 tests/marketplace_resources_test.py` confirms the real Lovelace preflight accepts Marketplace and legacy card resource paths;
- [ ] Home Assistant 18-language key/placeholder parity;
- [ ] frontend 18-language key/placeholder parity and locale fallback checks;
- [ ] backend 18-language message/placeholder parity;
- [ ] SV domain/branding audit;
- [ ] `git diff --check`/whitespace checks;
- [ ] HACS validation;
- [ ] Hassfest.
- [ ] for catalog submission: passing HACS action without ignored checks, Hassfest, a published release, packaged `brand/icon.png`, valid manifest and repository metadata; check current [catalog requirements](https://contributors.home-assistant.io/marketplace/guides/catalog/).
- [ ] for store/onboarding changes: check Marketplace installation/update discovery on HA 2026.11+ and legacy HACS compatibility on the declared minimum when available. Do not claim runtime acceptance without evidence.

Use the prepared [catalog submission materials](MARKETPLACE_DISTRIBUTION.md#catalog-submission-preparation) for publisher work. Re-read the live catalog/template and complete the exact release/action links before submitting; the stored patch and local package check do not prove an actual store install or catalog inclusion.

Record the exact Candidate SHA and Validate workflow run.

## 4. Functional/runtime acceptance

Runtime acceptance is required when the change affects Home Assistant behavior, data, entities or frontend output.

- [ ] deploy the exact Candidate SHA to the designated acceptance instance;
- [ ] record Candidate and actual Runtime SHA/version separately;
- [ ] perform the task-specific functional checks named by the active Issue/change;
- [ ] perform a normal Home Assistant reload/restart only when required by the changed code;
- [ ] do not add unrelated health/transport gates before functional acceptance;
- [ ] if a diagnostic patch proved a fix, integrate it into canonical source, remove the temporary path, create a new Candidate and retest the affected behavior;
- [ ] mark `Validated` only for the exact integrated Runtime SHA that actually passed the required checks.

For documentation-only changes, repository validation plus content review can be sufficient; do not invent a Home Assistant runtime deployment solely to validate Markdown.

## 5. User-facing checks

When applicable:

- [ ] generated dashboard opens successfully;
- [ ] Vehicle/Charging/Statistics/Trips/GPS/Wake-up/Notifications/System structure remains correct for the selected capabilities;
- [ ] compact vehicle-overview card works independently;
- [ ] changed user-facing strings remain complete across all 18 supported languages;
- [ ] labels remain concise enough for Home Assistant controls/cards;
- [ ] new/changed package entities appear with correct naming and controls;
- [ ] setup/options flow behaves correctly for a fresh config entry;
- [ ] multiple-vehicle behavior is not broken;
- [ ] missing optional vehicle capabilities degrade safely rather than creating fake values;
- [ ] missing third-party card dependencies produce a clear setup state rather than a broken dashboard.

## 6. Privacy/security review

Before promotion/release:

- [ ] no VIN, account/customer ID, exact location, GPS track, recipient name, credential, token or raw private export was added;
- [ ] public screenshots were visually inspected after opaque redaction;
- [ ] no `.storage` file or private package Store dump is committed;
- [ ] diagnostic examples use sanitized identifiers rather than real private values.

## 7. Stable promotion

After exact validation and explicit maintainer/user acceptance:

- [ ] verify `main` is still an ancestor of the exact Validated `develop` SHA;
- [ ] fast-forward `main` to that **same SHA**;
- [ ] do not create a new squash/rebase/cherry-pick commit for promotion;
- [ ] verify `main == develop` at the promotion point;
- [ ] create the tag/GitHub release from the promoted `main` SHA when a release is intended.

## 8. Release notes/documentation

- [ ] update `CHANGELOG.md` for user-facing changes;
- [ ] update README/installation/entity/feature/localisation documentation when the contract changed;
- [ ] keep still-open work in GitHub Issues rather than duplicating temporary version-specific runbooks in `docs/`;
- [ ] close or update the operative Issue with Candidate / Runtime / Validated and the final promotion/release SHA.
