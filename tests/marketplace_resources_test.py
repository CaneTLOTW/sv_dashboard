"""Exercise the actual card-resource preflight across the store migration."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/sv_dashboard"


def real_preflight():
    source = ast.parse((PACKAGE / "config_flow.py").read_text())
    flow = next(node for node in source.body
                if isinstance(node, ast.ClassDef) and node.name == "SvDashboardConfigFlow")
    method = next(node for node in flow.body
                  if isinstance(node, ast.FunctionDef)
                  and node.name == "_dashboard_card_resource_status")
    constants = ast.parse((PACKAGE / "const.py").read_text())
    required = next(ast.literal_eval(node.value) for node in constants.body
                    if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "REQUIRED_DASHBOARD_CARDS"
                            for target in node.targets))
    namespace = {"LOVELACE_DATA": "lovelace", "REQUIRED_DASHBOARD_CARDS": required}
    # Compile the actual method and actual package constants; no copied matcher.
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(PACKAGE / "config_flow.py"), "exec"), namespace)
    return namespace["_dashboard_card_resource_status"], required


class MarketplaceResourcesTest(unittest.TestCase):
    def setUp(self):
        self.preflight, self.required = real_preflight()

    def run_preflight(self, items, *, loaded=True):
        resources = SimpleNamespace(loaded=loaded, async_items=lambda: items)
        # Deliberately no HACS or Marketplace private runtime object.
        flow = SimpleNamespace(hass=SimpleNamespace(data={
            "lovelace": SimpleNamespace(resources=resources)
        }))
        return self.preflight(flow)

    def test_marketplace_source_paths_with_version_query(self):
        items = [{"type": "module", "url": f"/local/community/{hint}/{element}.js?v=2026.12"}
                 for _name, element, hint in self.required]
        self.assertEqual(self.run_preflight(items), [(name, True) for name, *_ in self.required])

    def test_legacy_and_mixed_aliases_are_already_registered_resources(self):
        items = [{"res_type": "module", "url": f"{prefix}/{hint}/{element}.js?v=old"}
                 for prefix in ("/hacsfiles", "/local/community")
                 for _name, element, hint in self.required]
        self.assertEqual(self.run_preflight(items), [(name, True) for name, *_ in self.required])

    def test_non_modules_and_missing_cards_do_not_pass(self):
        name, element, hint = self.required[0]
        items = [{"type": "css", "url": f"/local/community/{hint}/{element}.js"}]
        self.assertEqual(self.run_preflight(items), [(name, False) for name, *_ in self.required])

    def test_unloaded_registry_remains_unknown(self):
        self.assertIsNone(self.run_preflight([], loaded=False))
        self.assertIsNone(self.preflight(SimpleNamespace(hass=SimpleNamespace(data={}))))


if __name__ == "__main__":
    unittest.main()
