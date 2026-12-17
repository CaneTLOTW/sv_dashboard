import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { FRONTEND_TEXT } from "../custom_components/sv_dashboard/static/i18n.js";

const languages = "de en fr it es pt nl da nb sv fi pl cs sk hu ro sl hr".split(" ");

test("actual setup and missing-card copy names the current and legacy store in all 18 locales", () => {
  for (const language of languages) {
    const config = JSON.parse(fs.readFileSync(new URL(`../custom_components/sv_dashboard/translations/${language}.json`, import.meta.url), "utf8"));
    for (const value of [FRONTEND_TEXT.dashboard[language].install, config.config.step.dashboard_cards.description]) {
      assert.match(value, /Marketplace/, language);
      assert.match(value, /HACS/, language);
      assert.match(value, /2026\.11/, language);
    }
  }
});

test("the changed nested Italian and Spanish catalog is cache-busted too", () => {
  const core = fs.readFileSync(new URL("../custom_components/sv_dashboard/static/i18n-core.js", import.meta.url), "utf8");
  assert.match(core, /i18n-extra-west\.js\?v=0\.7\.3-beta\.29/);
});
