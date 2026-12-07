"""Live catalog refresh, availability and generated opencode route regressions."""
from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest.mock import patch

from state import catalog

ROOT = Path(__file__).resolve().parents[1]
kit = SourceFileLoader("live_catalog_kit", str(ROOT / "bin/agent-kit")).load_module()


class LiveCatalogTest(unittest.TestCase):
    def write_routing(self, root: Path, candidates: list[dict]) -> None:
        path = root / ".opencode" / "routing.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "modelClasses": {"cost-efficient-coding": {"candidates": candidates}},
        }), encoding="utf-8")

    def model(self, identifier: str, provider: str = "opencode", *, available: bool = True,
              classes: list[str] | None = None) -> dict:
        return {
            "id": identifier,
            "provider": provider,
            "classes": classes or ["balanced-coding"],
            "capabilities": ["coding", "toolcall"],
            "available": available,
            "costUnknown": True,
        }

    def catalog(self, models: list[dict]) -> dict:
        return {"harnesses": {"opencode": {"models": models}}}

    def test_refresh_flag_queries_native_catalog_without_tty(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            value = self.catalog([])
            args = argparse.Namespace(refresh_models=True, discover_models=False, reuse_model_lock=False)
            with patch.object(kit.model_catalog, "build_catalog", return_value=value) as build, \
                    patch.object(kit.model_catalog, "validate_catalog", return_value=[]), \
                    patch.object(kit.model_catalog, "write_catalog"), \
                    patch.object(kit.sys.stdin, "isatty", return_value=False):
                status, result = kit.ensure_model_catalog(root, {"harnesses": ["opencode"]}, args)
            self.assertEqual("refreshed", status)
            self.assertIs(value, result)
            self.assertTrue(build.call_args.kwargs["discover"])

            args = argparse.Namespace(refresh_models=False, discover_models=False, reuse_model_lock=False)
            with patch.object(kit.model_catalog, "build_catalog", return_value=value) as build, \
                    patch.object(kit.model_catalog, "validate_catalog", return_value=[]), \
                    patch.object(kit.model_catalog, "write_catalog"), \
                    patch.object(kit.sys.stdin, "isatty", return_value=False):
                status, _result = kit.ensure_model_catalog(root, {"harnesses": ["opencode"]}, args)
            self.assertEqual("created", status)
            self.assertFalse(build.call_args.kwargs["discover"])

    def test_successful_discovery_marks_missing_models_only_for_observed_providers(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.write_routing(root, [
                {"model": "opencode/stale", "provider": "opencode"},
                {"model": "opencode/current", "provider": "opencode"},
                {"model": "copilot/untouched", "provider": "copilot"},
            ])
            discovered = [self.model("opencode/current"), self.model("opencode/new")]
            with patch.object(catalog, "discover_models", return_value=(discovered, "harness")):
                value = catalog.build_catalog(root, ["opencode"])
            models = {item["id"]: item for item in value["harnesses"]["opencode"]["models"]}
            self.assertFalse(models["opencode/stale"]["available"])
            self.assertTrue(models["opencode/current"]["available"])
            self.assertTrue(models["opencode/new"]["available"])
            self.assertTrue(models["copilot/untouched"]["available"])

    def test_failed_discovery_keeps_configured_models_available(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.write_routing(root, [{"model": "opencode/stale", "provider": "opencode"}])

            def failed(*_args, **kwargs):
                diagnostics = kwargs.get("diagnostics")
                if isinstance(diagnostics, dict):
                    diagnostics["failure"] = "command-failed"
                return [], None

            with patch.object(catalog, "discover_models", side_effect=failed):
                value = catalog.build_catalog(root, ["opencode"])
            harness = value["harnesses"]["opencode"]
            self.assertTrue(harness["models"][0]["available"])
            self.assertEqual("command-failed", harness["discoveryFailure"]["failure"])

    def test_provider_filtered_discovery_does_not_disable_unprobed_providers(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.write_routing(root, [
                {"model": "opencode/stale", "provider": "opencode"},
                {"model": "copilot/stale", "provider": "copilot"},
            ])
            with patch.object(catalog, "discover_models", return_value=(
                    [self.model("copilot/current", "copilot")], "harness")) as discover:
                value = catalog.build_catalog(root, ["opencode"], providers_hint=["copilot"])
            self.assertEqual(["copilot"], discover.call_args.kwargs["providers_hint"])
            models = {item["id"]: item for item in value["harnesses"]["opencode"]["models"]}
            self.assertTrue(models["opencode/stale"]["available"])
            self.assertFalse(models["copilot/stale"]["available"])
            self.assertTrue(models["copilot/current"]["available"])

    def test_extra_models_allow_builtin_provider_without_policy_and_honor_allowed_boundary(self) -> None:
        models = [
            self.model("opencode/fresh"),
            self.model("openai/fresh", "openai"),
            self.model("copilot/fresh", "copilot"),
            self.model("opencode/offline", available=False),
        ]
        data = {"harnesses": ["opencode"], "profile": "generic"}
        value = self.catalog(models)
        ids = {item["id"] for item in kit.adapter_extra_models("opencode", data, value)}
        self.assertEqual({"opencode/fresh", "openai/fresh", "opencode/offline"}, ids)

        strict = {**data, "provider": {"default": "copilot", "allowed": ["copilot"], "strict": True}}
        self.assertEqual(["copilot/fresh"], [item["id"] for item in kit.adapter_extra_models("opencode", strict, value)])
        builtin = {**data, "provider": {"default": "opencode", "allowed": ["opencode"], "strict": True}}
        self.assertEqual(
            {"opencode/fresh", "opencode/offline"},
            {item["id"] for item in kit.adapter_extra_models("opencode", builtin, value)},
        )

    def test_generation_binds_current_builtin_models_and_keeps_capability_floors(self) -> None:
        templates = kit.harness_templates("opencode", extra_models=[self.model("opencode/current")])
        routes = json.loads(templates["routing.json"])
        candidates = [
            option
            for family in ("modelClasses", "reviewClasses", "qaClasses")
            for entry in routes[family].values()
            for option in entry.get("candidates", [])
        ]
        model_ids = {option["model"] for option in candidates}
        self.assertIn("opencode/current", model_ids)
        self.assertNotIn("opencode/mimo-v2.5-free", model_ids)
        self.assertNotIn("opencode/nemotron-3-ultra-free", model_ids)
        self.assertTrue(any(option["provider"] == "openai" for option in candidates))
        current = [
            option
            for option in routes["modelClasses"]["cost-efficient-coding"]["candidates"]
            if option["model"] == "opencode/current" and option["provider"] == "opencode"
        ]
        self.assertEqual(1, len(current))
        profile = current[0]["agent"]
        self.assertNotEqual("developer-low", profile)
        self.assertIn(f"agents/{profile}.md", templates)
        self.assertIn('model: "opencode/current"', templates[f"agents/{profile}.md"])
        self.assertNotIn(
            "opencode/current",
            {option["model"] for option in routes["modelClasses"]["strong-coding"]["candidates"]},
        )
        self.assertNotIn(
            "opencode/current",
            {option["model"] for option in routes["modelClasses"]["strongest-appropriate"]["candidates"]},
        )
        for name in ("developer-low", "reviewer", "qa-targeted"):
            self.assertIn(f"agents/{name}.md", templates)

    def test_project_model_metadata_orders_reviewer_and_worker_candidates(self) -> None:
        models = [
            self.model("github-copilot/a-cheap", "copilot"),
            self.model("github-copilot/b-plain", "copilot"),
            self.model("github-copilot/c-strong", "copilot"),
        ]
        data = {
            "harnesses": ["opencode"], "profile": "generic",
            "provider": {"default": "copilot", "allowed": ["copilot"], "strict": True},
            "model_metadata": {
                "github-copilot/c-strong": {"reviewCapability": "high", "costTier": "PREMIUM"},
                "copilot/github-copilot/a-cheap": {"reviewCapability": "low", "costTier": "ECONOMY"},
            },
        }
        extras = kit.adapter_extra_models("opencode", data, self.catalog(models))
        self.assertEqual(
            {"github-copilot/a-cheap", "github-copilot/c-strong"},
            {item["id"] for item in extras if item.get("metadataSource") == "project-override"},
        )
        templates = kit.harness_templates("opencode", extra_models=extras, allowed_providers=["copilot"])
        routes = json.loads(templates["routing.json"])

        def first(family: str, name: str) -> str:
            return routes[family][name]["candidates"][0]["model"]

        self.assertEqual("github-copilot/c-strong", first("reviewClasses", "independent-reviewer"))
        self.assertEqual("github-copilot/c-strong", first("reviewClasses", "specialist-review"))
        self.assertEqual("github-copilot/a-cheap", first("modelClasses", "cost-efficient-coding"))
        self.assertEqual("github-copilot/a-cheap", first("qaClasses", "qa-basic"))
        # Fallbacks follow descriptors too: a low reviewer never precedes a
        # medium one, and a premium worker is tried after standard ones.
        self.assertEqual(
            ["github-copilot/c-strong", "github-copilot/b-plain", "github-copilot/a-cheap"],
            [option["model"] for option in routes["reviewClasses"]["independent-reviewer"]["candidates"]],
        )
        self.assertEqual(
            ["github-copilot/a-cheap", "github-copilot/b-plain", "github-copilot/c-strong"],
            [option["model"] for option in routes["modelClasses"]["cost-efficient-coding"]["candidates"]],
        )

    def test_strict_provider_filter_blocks_other_discovered_adapters(self) -> None:
        extras = [self.model("opencode/current"), self.model("copilot/current", "copilot")]
        templates = kit.harness_templates("opencode", extra_models=extras, allowed_providers=["copilot"])
        routes = json.loads(templates["routing.json"])
        candidates = [
            option
            for family in ("modelClasses", "reviewClasses", "qaClasses")
            for entry in routes[family].values()
            for option in entry.get("candidates", [])
        ]
        self.assertEqual({"copilot"}, {option["provider"] for option in candidates})
        self.assertEqual({"copilot/current"}, {option["model"] for option in candidates})
        for option in candidates:
            self.assertNotEqual("developer-low", option["agent"])
            self.assertIn(f"agents/{option['agent']}.md", templates)
            self.assertIn(f'model: "{option["model"]}"', templates[f"agents/{option['agent']}.md"])
        self.assertNotIn("agents/developer-low-opencode.md", templates)

    def test_appended_candidates_get_unique_exact_model_profiles(self) -> None:
        extras = [
            self.model("opencode/fresh-a"),
            self.model("opencode/fresh-b"),
            self.model("opencode/offline", available=False),
        ]
        templates = kit.harness_templates("opencode", extra_models=extras)
        routes = json.loads(templates["routing.json"])
        assignments = [
            (family, class_name, option)
            for family in ("modelClasses", "reviewClasses", "qaClasses")
            for class_name, entry in routes[family].items()
            for option in entry.get("candidates", [])
        ]
        self.assertTrue(assignments)
        agents_by_model: dict[str, set[str]] = {}
        for model in ("opencode/fresh-a", "opencode/fresh-b"):
            agents_by_model[model] = {
                option["agent"] for _f, _c, option in assignments if option["model"] == model
            }
            self.assertTrue(agents_by_model[model], model)
            self.assertFalse(
                agents_by_model[model] & {"developer-low", "developer", "reviewer", "qa-basic"}, model
            )
        self.assertFalse(agents_by_model["opencode/fresh-a"] & agents_by_model["opencode/fresh-b"])
        # Every emitted candidate, static or appended, resolves to a file whose
        # frontmatter binds exactly that candidate model.
        for family, class_name, option in assignments:
            path = f"agents/{option['agent']}.md"
            self.assertIn(path, templates, (family, class_name, option))
            model_line = [
                line for line in templates[path].splitlines() if line.startswith("model: ")
            ]
            self.assertEqual([f'model: "{option["model"]}"'], model_line, (family, class_name, option))
        by_agent: dict[str, set[str]] = {}
        for _family, _class_name, option in assignments:
            by_agent.setdefault(option["agent"], set()).add(option["model"])
        for agent, models in by_agent.items():
            self.assertEqual(1, len(models), agent)
        self.assertNotIn("opencode/offline", {option["model"] for _f, _c, option in assignments})
        for family, _class_name, option in assignments:
            if family in ("reviewClasses", "qaClasses"):
                self.assertIn("edit: deny", templates[f"agents/{option['agent']}.md"], option)


if __name__ == "__main__":
    unittest.main()
