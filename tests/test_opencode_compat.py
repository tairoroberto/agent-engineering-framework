"""Acceptance coverage for portable OpenCode 1/2 adapters and CLI contracts."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from importlib.machinery import SourceFileLoader

from state import activity, catalog, opencode_compat as compat, environment

ROOT = Path(__file__).resolve().parents[1]
kit = SourceFileLoader("agent_kit_compat", str(ROOT / "bin/agent-kit")).load_module()


class OpenCodeCompatibilityTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for OpenCode plugin contract")
    def test_v2_compaction_preserves_context_and_rejects_stale_evidence(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            sdk = root / "node_modules/@opencode/plugin"
            sdk.mkdir(parents=True)
            (sdk / "package.json").write_text('{"type":"module","exports":"./index.js"}')
            (sdk / "index.js").write_text("export const Plugin = {define: x => x}")
            plugin = root / "plugin"
            shutil.copytree(ROOT / "harness/opencode-lifecycle-v2", plugin)
            state = root / ".agent-managed/agent-engineering-framework/state"
            state.mkdir(parents=True)
            (root / "python3").symlink_to(sys.executable)
            (state / "lifecycle.py").write_text(
                'import sys\nassert sys.argv[1:] == ["before-compact"]\ndata=open("result").read(); print(data)\n'
                'sys.exit(1 if "SOURCE_CHANGED" in data or "STATE_CHANGED" in data else 0)')
            script = """
              import plugin from "./plugin/index.mjs";
              import assert from "node:assert/strict";
              import {writeFileSync} from "node:fs";
              let hook;
              await plugin.setup({location:{directory:process.cwd()},session:{
                hook(name,fn){assert.equal(name,"compaction");hook=fn}
              }});
              const event={system:[{type:"text", text:"original"}]};
              const set=(result)=>writeFileSync("result",JSON.stringify({result,state:"state.json",references:["tasks.md"]}));
              set("DISABLED"); await hook(event); assert.equal(event.system.length,1);
              for (const status of ["BLOCKED", "STATE_CHANGED", "SOURCE_CHANGED"]) {
                set(status); await assert.rejects(hook(event));
                assert.deepEqual(event.system,[{type:"text", text:"original"}]);
              }
              set("CHECKPOINTED"); await hook(event);
              assert.equal(event.system.length,2);
              assert.equal(event.system[0].text,"original");
              assert.match(event.system[1].text,/state.json.*tasks.md/);
            """
            subprocess.run(["node", "--input-type=module", "-e", script], cwd=root, check=True,
                           env={**os.environ, "PATH":str(root)+os.pathsep+os.environ["PATH"]}, timeout=20)

    def test_reinstall_manifest_preserves_authorized_provider_order(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            path = root / '.agent-framework.toml'
            path.write_text('[provider]\ndefault = "auto"\nallowed = ["copilot", "jarvix-gateway"]\norder = ["jarvix-gateway", "copilot"]\nstrict = true\n')
            kit.write_manifest(root, 'flutter', ['opencode', 'copilot'], force=True,
                provider_default='auto', provider_allowed=['copilot', 'jarvix-gateway'], provider_strict=True)
            self.assertEqual(['jarvix-gateway', 'copilot'], kit.load_toml(path)['provider']['order'])

    def test_secondary_opencode_orchestrator_uses_an_authorized_model(self):
        model = {'id': 'jarvix-gateway/gpt-6.1-sol', 'provider': 'jarvix-gateway',
            'classes': ['strong-coding'], 'reasoningCapability': 'high',
            'toolCapability': 'high', 'supportsReasoning': True, 'supportsTools': True}
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            data = {'harnesses': ['copilot', 'opencode'], 'profile': 'flutter',
                'orchestrator_model': 'copilot/control',
                'provider': {'default': 'auto', 'allowed': ['copilot', 'jarvix-gateway'], 'strict': True}}
            lock = {'harnesses': {'opencode': {'models': [model]}}}
            kit.sync_harness_adapters(root, data, **kit.adapter_template_options('opencode', data, lock))
            text = (root / '.opencode/agents/orchestrator.md').read_text()
            self.assertIn('model: "jarvix-gateway/gpt-6.1-sol"', text)
            self.assertIn('provider=jarvix-gateway', text)
            self.assertNotIn('opencode/nemotron', text)

    def test_auto_orchestrator_selects_by_authorized_provider_order(self):
        models = [{'id': f'{provider}/control', 'provider': provider,
            'reasoningCapability': 'high', 'toolCapability': 'high',
            'supportsReasoning': True, 'supportsTools': True} for provider in ('opencode', 'jarvix-gateway', 'copilot')]
        data = {'harnesses': ['opencode'], 'orchestrator_model': 'auto',
            'provider': {'default': 'auto', 'allowed': ['copilot', 'jarvix-gateway'],
                'order': ['copilot', 'jarvix-gateway'], 'strict': True}}
        lock = {'harnesses': {'opencode': {'models': models}}}
        self.assertEqual('copilot/control', kit.select_orchestrator_model(ROOT, data, lock, None))
        data['orchestrator_model'] = 'jarvix-gateway/control'
        self.assertEqual('jarvix-gateway/control', kit.select_orchestrator_model(ROOT, data, lock, None))
        data['orchestrator_model'] = 'opencode/control'
        with self.assertRaises(SystemExit) as error:
            kit.select_orchestrator_model(ROOT, data, lock, None)
        self.assertEqual(2, error.exception.code)

    def test_reinstall_discovers_in_consumer_but_keeps_generated_config_staged(self):
        import argparse
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / 'opencode.json').write_text('{"provider":{"corporate":{}}}')
            before = {path: path.read_bytes() for path in root.rglob('*') if path.is_file()}
            args = argparse.Namespace(reuse_model_lock=False, discover_models=True, orchestrator_model=None)
            calls = []
            def discover(directory, harness, **kwargs):
                calls.append((directory, harness))
                self.assertEqual(root, directory)
                return [{'id': 'github-copilot/example', 'provider': 'copilot'}], 'harness'
            with patch.object(catalog, 'discover_models', side_effect=discover), patch.object(kit, 'select_orchestrator_model', return_value='auto'):
                value, _, _ = kit.preflight_reinstall_catalog(root, 'flutter', ['copilot', 'opencode'], args, None,
                    {'default': 'copilot', 'allowed': ['copilot'], 'strict': True})
            self.assertEqual([(root, 'copilot'), (root, 'opencode')], calls)
            self.assertTrue(value['harnesses']['opencode']['models'])
            self.assertEqual(before, {path: path.read_bytes() for path in root.rglob('*') if path.is_file()})

    def test_version_detection_accepts_both_release_formats_and_rejects_noise(self):
        for text, expected in (("1.2.3\n", 1), ("opencode v2.1.2", 2),
                               ("2.0.0-beta.4", 2), ("not installed", None),
                               ("error 2.1.2", None), ("3.0.0", 3)):
            with self.subTest(text=text):
                self.assertEqual(expected, compat.version_major(text))

    def test_init_discovery_timeout_is_not_retried_to_construct_error_message(self):
        import subprocess
        with tempfile.TemporaryDirectory() as raw, patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=1), patch.object(catalog.shutil, "which", return_value="/bin/opencode"), patch.object(catalog.subprocess, "run", side_effect=subprocess.TimeoutExpired("opencode", 30)) as run:
            root = Path(raw)
            value = catalog.build_catalog(root, ["opencode"], providers_hint=["copilot"])
            error = kit.missing_provider_models_error(root, ["opencode"], value,
                {"default": "copilot", "allowed": ["copilot"], "strict": True})
            self.assertIn("timeout", error)
            self.assertEqual(1, run.call_count)

    def test_v1_provider_probe_accepts_twelve_second_registry_startup(self):
        import subprocess
        def native(argv, **kwargs):
            if kwargs["timeout"] < 12:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            return subprocess.CompletedProcess(argv, 0, stdout="github-copilot/gpt-5.6-sol\n", stderr="")
        with patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=1), patch.object(catalog.shutil, "which", return_value="/bin/opencode"), patch.object(catalog.subprocess, "run", side_effect=native):
            status = catalog.provider_discovery_status(ROOT, "opencode", "copilot")
        self.assertEqual("available", status["state"])
        self.assertEqual(["github-copilot/gpt-5.6-sol"], status["models"])

    def test_v1_probe_reports_timeout_without_trying_another_provider_alias(self):
        import subprocess
        with patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=1), patch.object(catalog.shutil, "which", return_value="/bin/opencode"), patch.object(catalog.subprocess, "run", side_effect=subprocess.TimeoutExpired("opencode", 10)) as run:
            status = catalog.provider_discovery_status(ROOT, "opencode", "copilot")
        self.assertEqual("provider-unavailable", status["state"])
        self.assertEqual("timeout", status.get("failure"))
        self.assertEqual(["opencode", "models", "github-copilot"], status.get("command"))
        self.assertEqual(1, run.call_count)

    def test_v1_probe_classifies_auth_failure_without_leaking_stderr(self):
        import subprocess
        result = subprocess.CompletedProcess([], 1, stdout="", stderr="Authentication required. private-token-value")
        with patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=1), patch.object(catalog.shutil, "which", return_value="/bin/opencode"), patch.object(catalog.subprocess, "run", return_value=result):
            status = catalog.provider_discovery_status(ROOT, "opencode", "copilot")
        self.assertEqual("auth-required", status.get("failure"))
        self.assertNotIn("private-token-value", str(status))

    def test_failed_v2_probe_reports_actual_command_without_diagnosing_auth(self):
        status = {"state": "provider-unavailable", "models": []}
        with patch.object(compat, "installed_major", return_value=2), patch.object(catalog, "provider_discovery_status", return_value=status):
            error = kit.missing_provider_models_error(ROOT, ["opencode"], None,
                {"default": "copilot", "allowed": ["copilot"], "strict": True})
        self.assertIn("opencode models --standalone", error)
        self.assertNotIn("opencode models github-copilot", error)
        self.assertIn("does not prove an authentication failure", error)

    def test_v2_model_discovery_uses_only_supported_flags(self):
        calls = []
        def run(command, executable, root, **kwargs):
            calls.append(command)
            self.assertEqual(["opencode", "models", "--standalone"], command)
            return 0, "github-copilot/gpt-5.5\nopencode/big-pickle\nopenrouter/anthropic/claude-sonnet-4.5\n"
        with patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=2), patch.object(catalog, "run_discovery", side_effect=run), patch.object(catalog.shutil, "which", return_value="/bin/opencode"):
            models, source = catalog.discover_models(ROOT, "opencode", providers_hint=["copilot"])
            self.assertEqual("harness", source)
            self.assertEqual({"copilot", "opencode", "openrouter"}, {m["provider"] for m in models})
            self.assertIn("openrouter/anthropic/claude-sonnet-4.5", {m["id"] for m in models})
            status = catalog.provider_discovery_status(ROOT, "opencode", "copilot")
            self.assertEqual(["github-copilot/gpt-5.5"], status["models"])
            self.assertEqual("available", status["state"])
            filtered = catalog.probe_native_providers(ROOT, "opencode", ["copilot"])
            self.assertEqual(["copilot"], [m["provider"] for m in filtered])
        self.assertEqual(3, len(calls))

    def test_v2_failed_probe_does_not_retry_v1_flags_or_report_unavailable_provider_as_available(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=2), patch.object(catalog, "run_discovery", return_value=(1, "opencode/failure")) as run, patch.object(catalog.shutil, "which", return_value="/bin/opencode"):
            self.assertEqual(([], None), catalog.discover_models(ROOT, "opencode", providers_hint=["copilot"]))
            self.assertEqual(1, run.call_count)
            status = catalog.provider_discovery_status(ROOT, "opencode", "copilot")
            self.assertEqual("provider-unavailable", status["state"])
            self.assertEqual([], status["models"])

    def test_v1_keeps_rich_discovery_and_provider_filtered_fallback(self):
        def run(command, executable, root, **kwargs):
            if command == ["opencode", "models", "--verbose"]:
                return 0, 'opencode/big-pickle\n{"id":"big-pickle","providerID":"opencode","capabilities":{"reasoning":true}}\n'
            if command == ["opencode", "models", "github-copilot", "--verbose"]:
                return 1, ""
            if command == ["opencode", "models", "github-copilot"]:
                return 0, "github-copilot/gpt-5.5\n"
            self.fail(f"unsupported V1 command {command}")
        with patch.dict(os.environ, {}, clear=True), patch.object(compat, "installed_major", return_value=1), patch.object(catalog, "run_discovery", side_effect=run):
            models, _ = catalog.discover_models(ROOT, "opencode")
            self.assertIn("reasoning", models[0]["capabilities"])
            models = catalog.probe_native_providers(ROOT, "opencode", ["copilot"])
            self.assertEqual("copilot", models[0]["provider"])

    def test_compact_dispatch_preserves_evidence_and_omits_only_absent_context(self):
        capsule = dict(objective="Fix boundary", acceptanceCriteria=["ac-1"], decisions=["keep API"],
                       dependencies=[], paths=["answer.py"], gates=["check"], reviewFindings=[],
                       developerClosure={"gateIds":["unit"], "sourceFingerprint":"a"*64},
                       knownFailures=["check failed"], firstGate={"command":"python verify.py"},
                       partialChanges="diff evidence", customEmpty=[], enabled=False)
        for harness in ("opencode", "codex"):
            route = dict(harness=harness, agent="developer", provider="openai", model="example",
                         reasoningEffort="low")
            with patch.object(compat, "installed_major", return_value=2), patch.object(activity.shutil, "which", return_value="/fake"):
                wire = activity.execution_command(ROOT, route, capsule)[-1]
            self.assertEqual(wire.count("PROVIDER: openai"), 1)
            value = json.loads(wire.split("\n", 1)[1])
            self.assertEqual(value["capsule"], {k:v for k,v in capsule.items()
                                                 if k not in ("dependencies", "reviewFindings")})
            self.assertLess(len(wire), len(json.dumps({"dispatch":"fresh","capsule":capsule})))

    def test_fresh_dispatch_uses_isolated_v2_server_and_no_auto_approval(self):
        route = {"harness": "opencode", "agent": "developer", "model": "openai/gpt-5.5", "provider": "openai"}
        for major in (1, 2):
            with self.subTest(major=major), patch.object(compat, "installed_major", return_value=major), patch.object(activity.shutil, "which", return_value="/bin/opencode"):
                command = activity.execution_command(ROOT, {**route, "provider": "openai"}, {})
                self.assertEqual(major == 2, "--standalone" in command)
                self.assertEqual(major == 2, "--title" in command)
                if major == 2:
                    self.assertEqual("Framework developer", command[command.index("--title") + 1])
                self.assertEqual("openai/gpt-5.5", command[command.index("--model") + 1])
                self.assertTrue(command[-1].startswith("PROVIDER: openai\n\n"))
                for flag in ("--continue", "--session", "--fork", "--auto"):
                    self.assertNotIn(flag, command)

    def make_adapters(self, root):
        for name, text in kit.harness_templates("opencode", profile="flutter").items():
            path = root / ".opencode" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        skill = root / kit.MANAGED_REL / "skills/engineering-protocol/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text((ROOT / "skills/engineering-protocol/SKILL.md").read_text())

    def test_shared_adapters_expose_skills_routes_and_role_boundaries(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.make_adapters(root)
            self.assertEqual([], compat.validate_adapters(root))
            for path in (root / ".opencode/agents").glob("*.md"):
                text = path.read_text()
                self.assertIn("external_directory: ask", text)
                self.assertIn("V2 has no LSP runtime", text)
                if path.stem.startswith(("reviewer", "qa")):
                    self.assertIn("  edit: deny", text)
                    self.assertIn("  task: deny", text)
            reviewer = root / ".opencode/agents/reviewer.md"
            reviewer.unlink()
            self.assertTrue(any("routed agent missing: reviewer" in e for e in compat.validate_adapters(root)))

    def test_validator_rejects_missing_skill_description_and_bad_mode(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.make_adapters(root)
            skill = root / kit.MANAGED_REL / "skills/engineering-protocol/SKILL.md"
            skill.write_text("---\nname: engineering-protocol\n---\nbody\n")
            agent = root / ".opencode/agents/developer.md"
            agent.write_text(agent.read_text().replace("mode: subagent", "mode: primary"))
            errors = compat.validate_adapters(root)
            self.assertTrue(any("description missing" in e for e in errors))
            self.assertIn("OpenCode agent mode invalid: developer", errors)

    def test_jsonc_diagnostics_preserve_strings_and_never_expose_values(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            config = root / "opencode.jsonc"
            config.write_text('''{ // comment
              "plugin": ["private-plugin"], "server": {"secret": "DO_NOT_PRINT"},
              "url": "https://example.test/a,//b", /* comment */
            }''')
            self.assertEqual("https://example.test/a,//b", compat.read_jsonc(config)["url"])
            warnings = compat.configuration_warnings(root, 2)
            self.assertEqual(2, len(warnings))
            self.assertNotIn("DO_NOT_PRINT", " ".join(warnings))
            self.assertNotIn("private-plugin", " ".join(warnings))
            config.write_text('{"agents": {}}')
            self.assertTrue(compat.configuration_warnings(root, 1))

    def test_v2_mcp_jsonc_is_detected_but_legacy_plugin_never_proves_hooks_ready(self):
        class Runner:
            def run(self, argv, **kwargs):
                if "install-hooks" in argv:
                    raise AssertionError("must not install legacy hooks on V2")
                return environment.CommandResult(tuple(argv), 0, stdout="opencode v2.1.2\n")
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw)
            config = home / ".config/opencode/opencode.jsonc"
            config.parent.mkdir(parents=True)
            config.write_text('{"mcp": {"servers": {"ai-memory": {"type": "local", "command": ["ai-memory"]}}},}')
            plugin = config.parent / "plugins/ai-memory.ts"
            plugin.parent.mkdir()
            plugin.write_text("ai-memory legacy plugin")
            context = environment.EnvironmentContext(home, home, Runner(), "Linux", "arm64", lambda _: "/bin/opencode")
            checks = environment.AiMemoryRequirement(())._harness_checks(context, "opencode")
            self.assertEqual(environment.RequirementStatus.OK, checks[0].status)
            self.assertEqual(environment.RequirementStatus.PARTIAL, checks[1].status)
            config.write_text('{"mcp":{"servers":{"ai-memory":{"disabled":true}}}}')
            self.assertFalse(environment.json_mcp_server_configured(config))
            requirement = environment.AiMemoryRequirement(())
            operation = requirement._configure_integration(context, "ai-memory", "opencode", "hooks")
            self.assertFalse(operation.succeeded)
            preview = requirement._integration_preview(context, "ai-memory", "opencode", "hooks")
            self.assertNotIn("install-hooks", " ".join(preview))


if __name__ == "__main__":
    unittest.main()
