"""Exercise the actual integration-owned extra-module lifecycle, not HA stubs."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

PACKAGE = Path(__file__).resolve().parents[1] / "custom_components/sv_dashboard"
SOURCE = ast.parse((PACKAGE / "__init__.py").read_text())
NAMES = {"_register_hero_bootstrap", "_unregister_hero_bootstrap_if_unused"}
FUNCTIONS = [node for node in SOURCE.body if isinstance(node, ast.FunctionDef) and node.name in NAMES]


class HeroBootstrapRegistrationTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.entries = []
        self.hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(
            async_entries=lambda domain: self.entries))
        self.url = "/sv_dashboard/hero-bootstrap.js?v=test"
        namespace = {"HomeAssistant": object, "DOMAIN": "sv_dashboard",
                     "_HERO_BOOTSTRAP_MARKER": "registered", "HERO_BOOTSTRAP_URL": self.url,
                     "add_extra_js_url": lambda hass, url: self.calls.append(("add", url)),
                     "remove_extra_js_url": lambda hass, url: self.calls.append(("remove", url))}
        exec(compile(ast.Module(body=FUNCTIONS, type_ignores=[]), str(PACKAGE / "__init__.py"), "exec"), namespace)
        self.register = namespace["_register_hero_bootstrap"]
        self.remove = namespace["_unregister_hero_bootstrap_if_unused"]

    def test_setup_reload_multiple_entries_and_last_removal(self):
        self.register(self.hass)
        self.register(self.hass)
        self.entries[:] = [SimpleNamespace(entry_id="a"), SimpleNamespace(entry_id="b")]
        self.remove(self.hass, "a")
        self.assertEqual(self.calls, [("add", self.url)])
        self.entries[:] = [SimpleNamespace(entry_id="b")]
        self.remove(self.hass, "b")
        self.remove(self.hass, "b")
        self.register(self.hass)
        self.assertEqual(self.calls, [("add", self.url), ("remove", self.url), ("add", self.url)])

    def test_removal_after_entry_already_removed(self):
        self.register(self.hass)
        self.remove(self.hass, "a")
        self.assertEqual(self.calls, [("add", self.url), ("remove", self.url)])


if __name__ == "__main__":
    unittest.main()
