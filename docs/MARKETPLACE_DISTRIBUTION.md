# Marketplace distribution

SV Dashboard is one custom integration: `custom_components/sv_dashboard/`. It includes its frontend, translations and brand images. The public installation instructions remain in [Installation](INSTALLATION.en.md); publisher work is tracked in [#138](https://github.com/CaneTLOTW/sv_dashboard/issues/138). Runtime acceptance remains in [#134](https://github.com/CaneTLOTW/sv_dashboard/issues/134).

## Supported installation contract

| Area | SV Dashboard contract |
| --- | --- |
| Store | Marketplace on Home Assistant 2026.11+; legacy HACS on supported older versions. The declared minimum remains 2026.5.0. |
| Repository type | Integration. The bundled SV cards are not a separate dashboard-plugin repository. |
| Store metadata | Keep `hacs.json` and `hacs/action`. Marketplace shares these with HACS. |
| Category | `vehicles_transport.cars_evs` in the integration's `manifest.json`; not in `hacs.json`. |
| Archive | Standard GitHub source archive, selecting only `custom_components/sv_dashboard/`. No custom release ZIP, `zip_release` or `content_in_root` is needed. |
| Persistent data | Existing package Store data belongs outside the integration source directory; the store may replace that directory during an update. |
| Own frontend | One registered `/sv_dashboard/frontend.js?v=<version>` module served by the integration. Preserve this route. |
| Third-party cards | Accept resources installed under `/local/community/` and existing `/hacsfiles/` aliases. Use the existing registration; do not register an additional copy. |
| Resource setup | Follow the store's install dialog. It normally registers cards automatically; YAML-managed resources require the manual entry shown there. Refresh the browser and follow a restart prompt when one appears. |
| OAuth helper | A separate Home Assistant App on Home Assistant OS, outside this integration package and Marketplace. |

SV reads the normal Lovelace resource registry for its dependency preflight. It does not depend on private `hacs/*` WebSocket calls, `hass.data["hacs"]`, HACS storage files, or update-entity `release_summary`. No Marketplace-specific adapter is needed for this path. Backend registration remains a preliminary check; the browser verifies that the required custom elements actually loaded.

The installation guide describes migrated update entities and Repairs. A locally installed acceptance Candidate can be newer than the latest published release: Marketplace's release offer is not evidence of the actual installed Candidate SHA. Record both before any update or re-download.

## Package validation

Run the same checks as CI from the repository root:

```bash
python3 scripts/check_marketplace_distribution.py
python3 tests/marketplace_resources_test.py
```

The distribution check constructs a GitHub-shaped source archive from tracked package files and verifies their selected paths and bytes after extraction. It checks the domain, required frontend/brand/translation files and version agreement. With the current package this covers 97 files, including vendored frontend dependencies and all four brand images. `--archive /path/to/source.zip` can validate a separately downloaded source archive.

This verifies the package layout and contents. GitHub authentication, release selection, download availability and an actual Home Assistant install remain separate runtime/store checks. The workflow retains HACS validation and Hassfest without ignored checks.

The archive contract was checked against Home Assistant Core 2026.12.2, commit `9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd`: integration `resolve_content` selects the component directory, the standard archive path is used when `zip_release` is absent, and the installer verifies the written manifest/domain. See the [integration installer](https://github.com/home-assistant/core/blob/9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd/homeassistant/components/marketplace/repositories/integration.py) and [archive implementation](https://github.com/home-assistant/core/blob/9bb855bb1b7c3ac0427c71e3f6a77af9b6a27dcd/homeassistant/components/marketplace/repositories/base.py).

## Catalog submission preparation

Marketplace and HACS use the same `hacs/default` catalog. Adding this repository as a custom Integration repository already provides an installation route; catalog inclusion is a separate publisher action.

The snapshot checked on **2026-12-17** is `hacs/default` master commit `01c42f0df68f6a3660e3fea8cdeec6ad5079ef8a`. Its `integration` list has 6,468 entries and does **not** contain `CaneTLOTW/sv_dashboard`. Preparation is versioned here:

- [catalog-integration.patch](marketplace/catalog-integration.patch): one alphabetically placed addition, preserving the original file formatting.
- [catalog-request.json](marketplace/catalog-request.json): source commit/blob, neighboring entries, counts and patch digest.
- [catalog-pr-body.md](marketplace/catalog-pr-body.md): reviewable submission draft, with the remaining release/validation gates explicitly unchecked.

The patch has been checked against that snapshot and yields 6,469 sorted, unique entries. No catalog fork, pull request or reviewer request is created by this preparation. A stored patch is not evidence of catalog inclusion.

Before a future submission, the publisher must:

1. Complete the applicable [release checklist](RELEASE_CHECKLIST.md), including exact-SHA validation and accepted stable publication. Record the successful HACS and Hassfest runs and the release created after those checks in the draft. Existing stable release `v0.7.2` and public beta `v0.7.3-beta.2` are not evidence that a newer development Candidate has passed these gates.
2. Resolve SV's own branch policy: implementation stays on `develop`, accepted stable promotion is a fast-forward to `main`, and `main` becomes the repository default at the accepted promotion boundary. A branch named `main` is **SV policy**, not a universal Marketplace catalog requirement. Do not promote unaccepted code just to prepare the catalog entry.
3. Re-read the current catalog and its pull-request template. Check that the repository is still absent, and rebase/rebuild this minimal patch if its source has changed. In a separate catalog checkout, run `git apply --check` with the prepared patch before applying it, then validate JSON, sorted order and uniqueness.
4. Have the repository owner or major contributor submit through their personal account only when the release and action links are complete. Follow the current catalog template; do not request individual reviewers. Submission remains a separate authorized external action.

Until those gates are satisfied, #138 stays open for publisher readiness. Installation-only Codex work remains in the existing runtime handoff; Codex does not perform source edits, stable promotion or catalog submission.

## Official references

- [Marketplace user guide and migration](https://www.home-assistant.io/integrations/marketplace/)
- [Publish a custom integration](https://contributors.home-assistant.io/marketplace/guides/integrations/)
- [Catalog requirements and submission](https://contributors.home-assistant.io/marketplace/guides/catalog/)
- [Shared hacs.json reference](https://contributors.home-assistant.io/marketplace/reference/hacs-json/)

The store migration does not itself justify raising the package's minimum Home Assistant version or changing vehicle capability, authentication or climate-control behavior.
