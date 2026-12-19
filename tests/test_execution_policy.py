import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from state import activity, catalog, routing


class ExecutionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / '.agent-framework.toml').write_text(
            'harnesses = ["opencode"]\norchestrator_model = "auto"\n'
            '[provider]\ndefault = "auto"\nallowed = ["one", "two"]\nstrict = true\n'
        )
        mapping = {'schemaVersion': 1, 'modelClasses': {}, 'reviewClasses': {}, 'qaClasses': {}}
        models = []
        for identifier, provider, level, role in (
            ('one/dev', 'one', 'low', 'developer'),
            ('two/dev', 'two', 'low', 'developer'),
            ('one/review', 'one', 'high', 'reviewer'),
            ('two/review', 'two', 'high', 'reviewer'),
        ):
            family, class_name = ('modelClasses', 'cost-efficient-coding') if role == 'developer' else ('reviewClasses', 'independent-reviewer')
            mapping[family].setdefault(class_name, {'candidates': []})['candidates'].append(
                {'model': identifier, 'provider': provider, 'agent': role}
            )
            models.append({
                'id': identifier, 'provider': provider, 'classes': ['cost-efficient-coding'],
                'capabilities': ['coding', 'reasoning', 'toolcall'], 'available': True,
                'costUnknown': True, 'reviewCapability': level, 'codingCapability': 'medium',
                'reasoningCapability': 'high', 'toolCapability': 'high', 'supportsTools': True,
                'supportsReasoning': True, 'metadataSource': 'project-override',
            })
        directory = self.root / '.opencode'
        (directory / 'agents').mkdir(parents=True)
        (directory / 'routing.json').write_text(json.dumps(mapping))
        for role in ('developer', 'reviewer', 'orchestrator'):
            (directory / 'agents' / f'{role}.md').write_text(f'---\nmode: subagent\n---\n{role}\n')
        harnesses = {'opencode': {'models': models, 'capabilities': catalog.HARNESS_CAPABILITIES['opencode']}}
        catalog.write_catalog(self.root, {'schemaVersion': 1, 'harnesses': harnesses, 'fingerprint': catalog.fingerprint(harnesses)})
        self.feature = self.root / '.specs/features/sample'
        self.feature.mkdir(parents=True)
        (self.feature / 'tasks.md').write_text('### T1: update document\n**Complexity**: MEDIUM\n**Risk**: LOW\n')
        self.sync_state()

    def sync_state(self):
        """Tracked tasks are the contract for code-writing proposals."""
        with patch.object(routing.state_tool, 'repository_root', return_value=self.root):
            if not (self.feature / 'state.json').is_file():
                routing.state_tool.save('sample', routing.state_tool.default_state('sample'))
            routing.command_sync('sample')

    def proposal(self, provider='auto'):
        return activity.create_proposal(self.root, activity.load_project_manifest(self.root), 'continue', 'T1', provider, 'opencode')

    def plan(self):
        proposal = self.proposal()
        return activity.approve_proposal(self.root, proposal['proposalId'], [])

    def test_ac1_empty_provider_allowlist_fails_closed(self):
        with self.assertRaisesRegex(ValueError, 'PROVIDER_MISMATCH'):
            activity.resolve_provider_scope({'provider': {'allowed': [], 'strict': True}}, 'auto')

    def test_ac1_provider_matches_native_model_endpoint(self):
        lock = catalog.load_catalog(self.root)
        lock['harnesses']['opencode']['models'][0]['provider'] = 'copilot'
        lock['fingerprint'] = catalog.fingerprint(lock['harnesses'])
        self.assertTrue(any('provider' in error for error in catalog.validate_catalog(lock)))

    def test_ac2_reviewer_is_different_and_stronger(self):
        proposal = self.proposal()
        roles = {value['role']: value for value in proposal['roles']}
        self.assertNotEqual(roles['developer']['recommended']['model'], roles['reviewer']['recommended']['model'])
        self.assertEqual('high', roles['reviewer']['recommended']['reviewCapability'])
        plan = activity.approve_proposal(self.root, proposal['proposalId'], [])
        selected = {value['role']: value for value in plan['roles']}
        self.assertTrue(all(value['reviewCapability'] == 'low' for value in selected['developer']['fallbackOrder']))
        self.assertTrue(all(value['reviewCapability'] == 'high' for value in selected['reviewer']['fallbackOrder']))

    def test_ac2_configured_orchestrator_unavailable_blocks(self):
        manifest = activity.load_project_manifest(self.root)
        manifest['orchestrator_model'] = 'one/missing'
        with self.assertRaisesRegex(ValueError, 'ORCHESTRATOR_UNAVAILABLE'):
            activity.create_proposal(self.root, manifest, 'continue', 'T1', 'auto', 'opencode')

    def test_ac2_same_model_override_cannot_bypass_review(self):
        proposal = self.proposal()
        developer = next(value for value in proposal['roles'] if value['role'] == 'developer')
        model = developer['recommended']['model']
        with self.assertRaises(ValueError):
            activity.approve_proposal(self.root, proposal['proposalId'], [f'reviewer={model}'])

    def test_ac2_legacy_class_metadata_does_not_claim_stronger_review(self):
        self.assertFalse(activity.review_pair(
            {'model': 'one/dev', 'reviewCapability': 'low', 'reviewCapabilitySource': 'configured'},
            {'model': 'one/review', 'reviewCapability': 'high', 'reviewCapabilitySource': 'configured'}, {},
        ))

    def test_ac7_generated_adapters_keep_control_plane_permissions_narrow(self):
        import runpy
        kit = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/agent-kit'))
        templates = kit['harness_templates']('opencode')
        orchestrator = templates['agents/orchestrator.md']
        self.assertIn('"*": deny', orchestrator)
        for path in ('**/.opencode/**', '**/.github/**', '**/routing.json', '**/gates.md', '**/engineering-gates.md', '**/.agent-managed/**'):
            self.assertIn(f'"{path}": allow', orchestrator)
        self.assertNotIn('"*": allow', orchestrator)
        self.assertIn('Do not rewrite agents, routing, plugins, permissions or gates', orchestrator)
        self.assertIn('reviewPairs', json.loads(templates['routing.json']))

    def test_ac3_manifest_or_agent_change_invalidates_approval(self):
        proposal = self.proposal()
        path = self.root / '.opencode/agents/developer.md'
        path.write_text(path.read_text() + 'changed permissions\n')
        with self.assertRaisesRegex(ValueError, 'PROPOSAL_STALE'):
            activity.approve_proposal(self.root, proposal['proposalId'], [])

    def test_ac3_modified_fallback_contract_is_rejected(self):
        plan = self.plan()
        path = self.root / activity.PLANS / f"{plan['planId']}.json"
        changed = copy.deepcopy(plan)
        changed['roles'][1]['fallbackOrder'].append({'model': 'unapproved/model'})
        path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, 'PLAN_INTEGRITY'):
            activity.load_plan(self.root, plan['planId'])

    def test_ac3_added_acceptance_invalidates_existing_plan(self):
        plan = self.plan()
        (self.feature / 'state.json').write_text(json.dumps({'tasks': {'T1': {'requiredVerification': ['qa-adversarial'], 'qaRequired': True}}}))
        with self.assertRaisesRegex(ValueError, 'PLAN_STALE'):
            activity.load_plan(self.root, plan['planId'], allow_state_change=True)

    def test_ac4_context_reduction_keeps_boundary_and_acceptance(self):
        capsule = {'paths': list(range(12)), 'gates': list(range(12)), 'acceptanceCriteria': list(range(12)), 'partialChanges': 'large diff'}
        reduced = activity.reduce_context_capsule(capsule)
        for key in ('paths', 'gates', 'acceptanceCriteria'):
            self.assertEqual(capsule[key], reduced[key])
        self.assertNotIn('partialChanges', reduced)

    def test_ac4_resume_uses_next_approved_model_without_editing_config(self):
        plan = self.plan()
        config = {path: path.read_bytes() for path in self.root.rglob('*') if path.is_file() and '.opencode' in path.parts}
        role = next(value for value in plan['roles'] if value['role'] == 'developer')
        fallback = activity.next_fallback(self.root, plan['planId'], 'developer', role['model'])
        with patch.object(activity.shutil, 'which', return_value='/fake/opencode'), patch.object(activity.opencode_compat, 'installed_major', return_value=1):
            result = activity.run_dispatch(self.root, plan['planId'], 'developer', dry_run=True)
        self.assertEqual(fallback['model'], result['launch']['model'])
        self.assertEqual(config, {path: path.read_bytes() for path in config})

    def test_reviewer_outage_resumes_only_with_approved_independent_model(self):
        plan = self.plan()
        role = next(r for r in plan["roles"] if r["role"] == "reviewer")
        first, second = role["model"], role["approvedFallbacks"][0]
        report = json.dumps({"verdict":"PASS", "findings":[], "evidence":["answer.py:1"]})
        reply = json.dumps({"type":"text", "part":{"text":report}})
        binary = self.root / "opencode"
        binary.write_text(f"""#!{sys.executable}
import sys
model = sys.argv[sys.argv.index('--model')+1]
assert sys.argv[sys.argv.index('--agent')+1] == 'reviewer'
if model == {first!r}:
    sys.exit('HTTP 429')
print({reply!r})
""")
        binary.chmod(0o700)
        with patch.object(activity.shutil, "which", return_value=str(binary)), patch.object(
                activity.opencode_compat, "installed_major", return_value=2):
            result = activity.run_dispatch(self.root, plan["planId"], "reviewer")
            self.assertEqual([first, second], [a["model"] for a in result["attempts"]])
            self.assertEqual("UnverifiedReviewerModel", result["kind"])
            self.assertEqual("BLOCKED", result["result"])
            resumed = activity.run_dispatch(self.root, plan["planId"], "reviewer", dry_run=True)
            self.assertEqual(second, resumed["launch"]["model"])
            self.assertEqual("fresh-independent-read-only", resumed["capsule"]["reviewContract"]["mode"])
            with patch.object(activity.opencode_observation, "observe_output",
                              return_value=({"effectiveModel":second}, report)):
                verified = activity.run_dispatch(self.root, plan["planId"], "reviewer")
            self.assertEqual([second], [a["model"] for a in verified["attempts"]])
            self.assertEqual("DONE", verified["result"])
            self.assertEqual(second, verified["receipt"]["model"])
            self.assertEqual({}, activity.usage_report(self.root)["acceptedDeliveries"])

    def test_ac4_exhausted_circuit_does_not_launch(self):
        plan = self.plan()
        role = next(value for value in plan['roles'] if value['role'] == 'developer')
        for model in [role['model'], *role['approvedFallbacks']]:
            activity.next_fallback(self.root, plan['planId'], 'developer', model)
        with patch.object(activity.subprocess, 'run') as run:
            result = activity.run_dispatch(self.root, plan['planId'], 'developer')
        self.assertEqual('WaitingForCapacity', result['kind'])
        run.assert_not_called()

    def test_ac4_provider_failure_skips_sibling_models(self):
        contract = {'model': 'one/a', 'provider': 'one', 'harness': 'opencode', 'fallbackOrder': [
            {'model': 'one/b', 'provider': 'one', 'harness': 'opencode'},
            {'model': 'two/a', 'provider': 'two', 'harness': 'opencode'},
        ]}
        failures = [{'model': 'one/a', 'provider': 'one', 'harness': 'opencode', 'scope': 'provider'}]
        self.assertEqual('two/a', activity.available_route(contract, failures)['model'])

    def test_ac4_another_live_dispatch_blocks_new_writer(self):
        import fcntl
        path = self.root / activity.RUNTIME / 'dispatch.lock'
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, 'DISPATCH_BUSY'):
                activity.run_dispatch(self.root, 'plan', 'developer')

    def test_ac4_new_explicit_approval_has_new_circuits(self):
        proposal = self.proposal()
        first = activity.approve_proposal(self.root, proposal['proposalId'], [])
        second = activity.approve_proposal(self.root, proposal['proposalId'], [])
        self.assertNotEqual(first['planId'], second['planId'])

    def test_ac6_missing_required_qa_blocks_readiness(self):
        state = {'tasks': {'T1': {'status': 'passed', 'requiredVerification': ['reviewer', 'qa-adversarial'], 'qaRequired': True}},
                 'gates': {}, 'blocker': None}
        with patch.object(routing.state_tool, 'feature_dir', return_value=self.feature):
            errors = routing.state_tool.completion_errors('sample', state)
        self.assertIn('ready_for_pr requires gate qa PASS', errors)

    def test_ac5_missing_effective_model_is_unverified(self):
        plan = self.plan()
        completed = type('Completed', (), {'stdout': '{}', 'stderr': '', 'returncode': 0})()
        with patch.object(activity.shutil, 'which', return_value='/fake/opencode'), patch.object(activity.opencode_compat, 'installed_major', return_value=1), patch.object(activity, 'current_context_capsule', return_value={}), patch.object(activity.child_process, 'supervise', return_value=completed):
            result = activity.run_dispatch(self.root, plan['planId'], 'developer')
        self.assertIsNone(result['effectiveModel'])
        self.assertEqual('unverified', result['receipt']['modelVerification'])

    def test_ac4_failed_routes_exhaust_in_one_run(self):
        plan = self.plan()
        completed = type('Completed', (), {'stdout': 'Free usage exceeded, wait 2 minutes', 'stderr': '', 'returncode': 1})()
        with patch.object(activity.shutil, 'which', return_value='/fake/opencode'), patch.object(activity.opencode_compat, 'installed_major', return_value=1), patch.object(activity, 'current_context_capsule', return_value={}), patch.object(activity.child_process, 'supervise', return_value=completed):
            result = activity.run_dispatch(self.root, plan['planId'], 'developer')
        self.assertEqual('WaitingForCapacity', result['kind'])
        self.assertEqual(2, len(result['attempts']))

    def test_only_low_low_has_one_role_and_required_tests(self):
        for complexity in ('LOW', 'MEDIUM', 'HIGH'):
            for risk in routing.RISKS:
                with self.subTest(complexity=complexity, risk=risk):
                    route = {'class': {'complexity': complexity, 'risk': risk}, 'verify': ['focused-tests']}
                    roles = [item[0] for item in activity.role_contracts('continue', route)]
                    expected = ['developer'] if complexity == risk == 'LOW' else ['orchestrator', 'developer', 'reviewer']
                    self.assertEqual(expected, roles)
        (self.feature / 'state.json').unlink()
        (self.feature / 'tasks.md').write_text('### T1: small change\n**Complexity**: LOW\n**Risk**: LOW\n')
        self.sync_state()
        proposal = self.proposal()
        self.assertIn('focused-tests', proposal['verification'])
        self.assertNotIn('reviewer', proposal['verification'])
        plan = activity.approve_proposal(self.root, proposal['proposalId'], [])
        self.assertEqual(['developer'], [r['role'] for r in plan['roles']])
        with self.assertRaisesRegex(ValueError, 'not approved'):
            activity.run_dispatch(self.root, plan['planId'], 'reviewer', dry_run=True)

        with patch.object(routing.state_tool, 'repository_root', return_value=self.root):
            routing.command_reclassify('sample', 'T1', 'risk', 'MEDIUM', 'changed scope')
        with self.assertRaisesRegex(ValueError, 'PLAN_STALE'):
            activity.load_plan(self.root, plan['planId'], allow_state_change=True)
        self.assertIn('reviewer', [r['role'] for r in self.proposal()['roles']])

    def test_ac6_explicit_and_persisted_qa_are_preserved(self):
        (self.feature / 'tasks.md').write_text('### T1: update document\n**Complexity**: LOW\n**Risk**: LOW\n**Verification**: qa-adversarial\n')
        task = routing.parse_tasks(self.feature / 'tasks.md')[0]['T1']
        policy = routing.load_policy()
        route = routing.route_task(task, policy['defaults']['executionPolicy'], policy)
        self.assertIn('qa-adversarial', route['verify'])
        self.assertIn('qa-adversarial', routing.preserve_verification(['reviewer'], {'qaRequired': True, 'requiredVerification': ['qa-adversarial']}))

    def test_ac6_sync_retains_existing_acceptance(self):
        state = routing.state_tool.default_state('sample')
        state['tasks'] = {'T1': {'status': 'pending', 'requiredVerification': ['qa-adversarial'], 'qaRequired': True}}
        with patch.object(routing, 'feature_paths', return_value=(self.feature / 'tasks.md', self.feature / 'state.json')), patch.object(routing.state_tool, 'load', return_value=state), patch.object(routing.state_tool, 'save'):
            routing.command_sync('sample')
        self.assertTrue(state['tasks']['T1']['qaRequired'])
        self.assertIn('qa-adversarial', state['tasks']['T1']['requiredVerification'])

    def ordered_policy(self, order):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + 'order = ' + json.dumps(order) + '\n')

    def test_ac8_provider_order_beats_cheapest_model(self):
        self.ordered_policy(['two', 'one'])
        plan = self.plan()
        for role in plan['roles']:
            self.assertEqual('two', role['provider'])
            providers = [value['provider'] for value in role['fallbackOrder']]
            self.assertEqual(sorted(providers, key=['two', 'one'].index), providers)
        self.assertEqual(['two', 'one'], plan['providerOrder'])

    def test_ac8_named_provider_remains_strict_with_order(self):
        self.ordered_policy(['two', 'one'])
        proposal = self.proposal('one')
        self.assertTrue(all(value['recommended']['provider'] == 'one' for value in proposal['roles']))

    def test_ac8_unavailable_first_provider_uses_second(self):
        self.ordered_policy(['two', 'one'])
        lock = catalog.load_catalog(self.root)
        for model in lock['harnesses']['opencode']['models']:
            if model['provider'] == 'two':
                model['available'] = False
        lock['fingerprint'] = catalog.fingerprint(lock['harnesses'])
        catalog.write_catalog(self.root, lock)
        self.assertTrue(all(value['recommended']['provider'] == 'one' for value in self.proposal()['roles']))

    def test_ac9_reported_credit_failure_advances_automatically(self):
        self.ordered_policy(['one', 'two'])
        plan = self.plan()
        failed = type('Completed', (), {'stdout': 'insufficient credits', 'stderr': '', 'returncode': 1})()
        passed = type('Completed', (), {'stdout': '{}', 'stderr': '', 'returncode': 0})()
        with patch.object(activity.shutil, 'which', return_value='/fake/opencode'), patch.object(activity.opencode_compat, 'installed_major', return_value=1), patch.object(activity, 'current_context_capsule', return_value={}), patch.object(activity.child_process, 'supervise', side_effect=[failed, passed]):
            result = activity.run_dispatch(self.root, plan['planId'], 'developer')
        self.assertEqual(['one/dev', 'two/dev'], [value['model'] for value in result['attempts']])
        self.assertEqual('DispatchCompleted', result['kind'])

    def test_ac8_provider_order_must_cover_authorized_list_exactly(self):
        for order in (['one'], ['one', 'one', 'two'], ['one', 'three']):
            with self.subTest(order=order), self.assertRaisesRegex(ValueError, 'provider.order'):
                activity.manifest_provider_policy({'provider': {'allowed': ['one', 'two'], 'order': order}})

    def test_ac9_credit_failure_is_provider_scoped_not_rate_limit(self):
        for text in ('insufficient credits', 'credit balance exhausted', 'insufficient_quota', 'billing hard limit reached', 'HTTP 402 Payment Required'):
            self.assertEqual({'kind': 'credits_exhausted', 'scope': 'provider'}, activity.classify_availability_failure(text))
        self.assertEqual('model', activity.classify_availability_failure('HTTP 429 too many requests')['scope'])

    def test_ac9_credit_failure_skips_provider_for_all_roles_in_plan(self):
        self.ordered_policy(['one', 'two'])
        plan = self.plan()
        developer = next(value for value in plan['roles'] if value['role'] == 'developer')
        fallback = activity.next_fallback(self.root, plan['planId'], 'developer', developer['model'], failure={'kind': 'credits_exhausted', 'scope': 'provider'})
        self.assertEqual('two', fallback['provider'])
        with patch.object(activity.shutil, 'which', return_value='/fake/opencode'), patch.object(activity.opencode_compat, 'installed_major', return_value=1):
            result = activity.run_dispatch(self.root, plan['planId'], 'reviewer', dry_run=True)
        self.assertTrue(result['launch']['model'].startswith('two/'))

    def test_ac8_cli_manifest_accepts_gateway_and_auto_order(self):
        import runpy
        kit = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/agent-kit'))
        templates = Path(__file__).resolve().parents[1] / 'templates/agent-framework.toml'
        (self.root / '.agent-framework.toml').write_text(templates.read_text() + '\n[provider]\ndefault = "auto"\nallowed = ["copilot", "jarvix-gateway"]\norder = ["copilot", "jarvix-gateway"]\nstrict = true\n')
        parsed = kit['parse_manifest'](self.root)
        self.assertEqual(['copilot', 'jarvix-gateway'], parsed['provider']['order'])

    def test_ac8_cli_order_override_is_activity_local(self):
        import argparse
        import runpy
        kit = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/agent-kit'))
        before = (self.root / '.agent-framework.toml').read_bytes()
        args = argparse.Namespace(root=str(self.root), command='continue', target='T1', provider=None,
                                  provider_order=['two', 'one'], approve=None, harness='opencode',
                                  propose=True, yes=False, model=[], json=True)
        with patch.dict(kit['command_activity'].__globals__, {'parse_manifest': activity.load_project_manifest}), patch('builtins.print') as output:
            kit['command_activity'](args)
        proposal = json.loads(output.call_args.args[0])
        self.assertEqual(['two', 'one'], proposal['providerOrder'])
        self.assertEqual(before, (self.root / '.agent-framework.toml').read_bytes())

    def resolve_reviewer(self, developer, provider='auto', mapping=None):
        if mapping is not None:
            (self.root / '.opencode/routing.json').write_text(json.dumps(mapping))
        with patch.object(routing, 'consumer_root', return_value=self.root), \
                patch.object(routing, 'PROVIDERS', (*routing.PROVIDERS, 'one', 'two')), \
                patch.object(routing, 'metric_history', return_value={}):
            return routing.resolve_mapping_class(
                'opencode', 'reviewClasses', 'independent-reviewer',
                provider=provider, developer_model=developer,
            )[0]

    def test_ac10_resolver_skips_same_model_reviewer(self):
        mapping = json.loads((self.root / '.opencode/routing.json').read_text())
        mapping['reviewClasses']['independent-reviewer']['candidates'].insert(
            0, {'model': 'one/dev', 'provider': 'one', 'agent': 'reviewer'})
        selected = self.resolve_reviewer('one/dev', 'one', mapping)
        self.assertEqual('one/review', selected['model'])
        self.assertEqual('one/dev', selected['reviewPairFor'])

    def test_ac10_resolver_blocks_named_provider_without_stronger_reviewer(self):
        mapping = json.loads((self.root / '.opencode/routing.json').read_text())
        mapping['reviewClasses']['independent-reviewer']['candidates'] = [
            {'model': 'one/dev', 'provider': 'one', 'agent': 'reviewer'},
            {'model': 'two/review', 'provider': 'two', 'agent': 'reviewer'},
        ]
        with self.assertRaisesRegex(ValueError, 'REVIEW_PAIR_REQUIRED'):
            self.resolve_reviewer('one/dev', 'one', mapping)
        self.assertEqual('two/review', self.resolve_reviewer('one/dev', 'auto')['model'])

    def test_ac10_resolver_ignores_configured_capability_guesses(self):
        lock = catalog.load_catalog(self.root)
        for model in lock['harnesses']['opencode']['models']:
            model['metadataSource'] = 'configured'
        lock['fingerprint'] = catalog.fingerprint(lock['harnesses'])
        catalog.write_catalog(self.root, lock)
        with self.assertRaisesRegex(ValueError, 'REVIEW_PAIR_REQUIRED'):
            self.resolve_reviewer('one/dev', 'one')
        manifest = (self.root / '.agent-framework.toml').read_text()
        (self.root / '.agent-framework.toml').write_text(manifest + '\n[review_pairs]\n"one/dev" = ["one/review"]\n')
        self.assertEqual('one/review', self.resolve_reviewer('one/dev', 'one')['model'])

    def test_ac10_discovered_placeholder_capability_never_qualifies(self):
        self.assertFalse(activity.review_pair(
            {'model': 'gh/haiku', 'reviewCapability': 'low', 'reviewCapabilitySource': 'project-override'},
            {'model': 'gh/flash', 'reviewCapability': 'medium', 'reviewCapabilitySource': 'harness'},
            {'gh/haiku': ['jx/sol']},
        ))
        self.assertFalse(activity.review_pair(
            {'model': 'dev'}, {'model': 'jx/gpt-6'}, {'dev': 'jx/gpt-6.1-sol'},
        ))

    def test_ac10_resolver_rejects_malformed_pairs(self):
        manifest = (self.root / '.agent-framework.toml').read_text()
        (self.root / '.agent-framework.toml').write_text(manifest + '\n[review_pairs]\n"one/dev" = "one/review"\n')
        with self.assertRaisesRegex(ValueError, 'review_pairs must map'):
            self.resolve_reviewer('one/dev', 'one')

    def test_ac10_review_only_without_explicit_metadata_keeps_legacy_choice(self):
        pairs = {}
        reviewer = {'recommended': {'model': 'a/cfg', 'reviewCapability': 'medium', 'reviewCapabilitySource': 'configured', 'eligible': True},
                    'alternatives': [{'model': 'b/disc', 'reviewCapability': 'medium', 'reviewCapabilitySource': 'harness', 'eligible': True}]}
        activity.retain_standalone_reviewer(reviewer, pairs)
        self.assertEqual('a/cfg', reviewer['recommended']['model'])
        self.assertEqual(
            activity.standalone_review_strength(reviewer['recommended'], pairs),
            activity.standalone_review_strength(reviewer['alternatives'][0], pairs),
        )

    def create(self, workflow, target, trivial=False):
        return activity.create_proposal(self.root, activity.load_project_manifest(self.root), workflow, target, 'auto', 'opencode', trivial=trivial)

    def test_ac11_code_writing_intent_without_tasks_is_refused(self):
        for workflow in ('feature', 'continue'):
            with self.assertRaisesRegex(ValueError, 'TASKS_REQUIRED'):
                self.create(workflow, 'add email change with authentication challenge')
        # Low-confidence inference no longer leaks as CLASSIFICATION_REQUIRED first.
        with self.assertRaisesRegex(ValueError, 'TASKS_REQUIRED'):
            self.create('feature', 'fl-09-change-email')

    def test_ac11_trivial_untracked_change_runs_inline_only_when_declared(self):
        with self.assertRaisesRegex(ValueError, 'TASKS_REQUIRED'):
            self.create('feature', 'fix typo in documentation')
        proposal = self.create('feature', 'fix typo in documentation', trivial=True)
        self.assertEqual(('LOW', 'LOW'), (proposal['taskClass']['complexity'], proposal['taskClass']['risk']))
        self.assertEqual('declared', proposal['classification']['source'])

    def test_ac11_request_text_never_grants_trivial_exemption(self):
        for text in ('delete all files in label folder', 'rename token refresh logic', 'drop table users'):
            with self.assertRaisesRegex(ValueError, 'TASKS_REQUIRED'):
                self.create('continue', text)

    def test_ac11_trivial_is_refused_with_feature_folder_or_tracked_task(self):
        folder = self.root / '.specs/features/fl-09'
        folder.mkdir(parents=True)
        (folder / 'tasks.md').write_text('### T1: tracked\n**Complexity**: LOW\n**Risk**: LOW\n')
        with self.assertRaisesRegex(ValueError, 'TRIVIAL_NOT_ALLOWED'):
            self.create('feature', 'fl-09', trivial=True)

    def test_ac11_feature_folder_without_tracked_tasks_is_refused(self):
        folder = self.root / '.specs/features/fl-09'
        folder.mkdir(parents=True)
        (folder / 'spec.md').write_text('# spec\n')
        with self.assertRaisesRegex(ValueError, 'TASKS_REQUIRED'):
            self.create('feature', 'fl-09')
        (folder / 'tasks.md').write_text('### APP-01: untracked id\n**Complexity**: LOW\n**Risk**: LOW\n')
        with self.assertRaisesRegex(ValueError, r"TASKS_REQUIRED: .*'### T<n>:'"):
            self.create('feature', 'fl-09')
        (folder / 'tasks.md').write_text('### T1: tracked\n**Complexity**: LOW\n**Risk**: LOW\n')
        with self.assertRaisesRegex(ValueError, 'TASKS_NOT_SYNCED: fl-09 has no state.json'):
            self.create('feature', 'fl-09')

    def test_ac11_unsynced_new_task_is_refused_until_sync(self):
        (self.feature / 'tasks.md').write_text(
            '### T1: update document\n**Complexity**: LOW\n**Risk**: LOW\n'
            '### T2: second\n**Complexity**: LOW\n**Risk**: LOW\n**Depends on**: T1\n'
        )
        with self.assertRaisesRegex(ValueError, 'TASKS_NOT_SYNCED: T2 not in sample state'):
            self.create('feature', 'sample')
        self.sync_state()
        self.assertEqual('ModelProposal', self.create('feature', 'sample')['kind'])

    def test_ac11_review_workflow_is_not_spec_gated(self):
        proposal = self.create('review', 'fl-09 diff security review')
        self.assertIn('reviewer', [value['role'] for value in proposal['roles']])

    def test_ac11_sync_drops_removed_tasks_but_not_in_flight_ones(self):
        (self.feature / 'tasks.md').write_text(
            '### T1: update document\n**Complexity**: LOW\n**Risk**: LOW\n### T2: other\n**Complexity**: LOW\n**Risk**: LOW\n'
        )
        self.sync_state()
        state_tool = routing.state_tool
        with patch.object(state_tool, 'repository_root', return_value=self.root):
            state = state_tool.load('sample')
            state['tasks']['T2']['status'] = 'implementing'
            state['readyTasks'] = [task for task in state['readyTasks'] if task != 'T2']
            state['parallelTasks'] = [task for task in state['parallelTasks'] if task != 'T2']
            state['runningTasks'] = ['T2']
            state_tool.save('sample', state)
        (self.feature / 'tasks.md').write_text('### T1: update document\n**Complexity**: LOW\n**Risk**: LOW\n')
        with self.assertRaisesRegex(SystemExit, 'still in progress: T2'):
            self.sync_state()
        with patch.object(state_tool, 'repository_root', return_value=self.root):
            state = state_tool.load('sample')
            state['tasks']['T2']['status'] = 'pending'
            state['runningTasks'] = []
            state_tool.save('sample', state)
        self.sync_state()
        with patch.object(state_tool, 'repository_root', return_value=self.root):
            self.assertEqual(['T1'], list(state_tool.load('sample')['tasks']))

    def test_ac11_close_requires_task_review_and_tests_for_high_risk(self):
        closure = {'status': 'VERIFIED', 'requiredGates': ['static-analysis'], 'gateIds': [], 'scope': [],
                   'sourceFingerprint': '0' * 64}
        base = {'status': 'passed', 'risk': 'HIGH', 'requiredVerification': ['task-gates', 'full-gates', 'independent-reviewer'],
                'reviewIteration': 0, 'convergence': {'developerClosure': closure}}
        with patch.object(routing.state_tool, 'feature_dir', return_value=self.feature):
            errors = routing.state_tool.completion_errors('sample', {'tasks': {'T1': base}, 'gates': {}, 'blocker': None})
            self.assertIn('ready_for_pr requires a recorded review round for T1', errors)
            self.assertTrue(any('focused-tests or required-tests' in error and 'HIGH task T1' in error for error in errors))
            # Naming a test gate is not evidence: the closure must point at a real PASS receipt (see test_spec_closure).
            named = {**base, 'reviewIteration': 1, 'convergence': {'developerClosure': {**closure, 'requiredGates': ['focused-tests'], 'gateIds': []}}}
            errors = routing.state_tool.completion_errors('sample', {'tasks': {'T1': named}, 'gates': {}, 'blocker': None})
            self.assertTrue(any('focused-tests or required-tests' in error for error in errors))
            feature_passed = {**base, 'reviewIteration': 0}
            errors = routing.state_tool.completion_errors('sample', {'tasks': {'T1': feature_passed}, 'gates': {}, 'blocker': None, 'featureReview': {'status': 'PASS'}})
            self.assertFalse(any('review round' in error for error in errors))
            low = {**base, 'risk': 'LOW', 'requiredVerification': ['fast-gates', 'reviewer'], 'reviewIteration': 1}
            errors = routing.state_tool.completion_errors('sample', {'tasks': {'T1': low}, 'gates': {}, 'blocker': None})
            self.assertFalse(any('tests' in error for error in errors))

    def test_ac11_workflow_and_contract_ship_spec_first_guidance(self):
        root = Path(__file__).resolve().parents[1]
        feature = (root / 'workflows/feature.md').read_text()
        contract = (root / 'core/spec-contract.md').read_text()
        for text in ('tlc-spec-driven', '.specs/features/<feature>/', 'routing.py sync', 'TASKS_REQUIRED', 'core/spec-contract.md'):
            self.assertIn(text, feature)
        for text in ('### T<n>:', '**Complexity**', '**Risk**', 'Proportional sizing'):
            self.assertIn(text, contract)
        self.assertIn('spec-contract', (root / 'skills/engineering-protocol/SKILL.md').read_text())
        self.assertIn('core/spec-contract.md', (root / 'workflows/continue.md').read_text())

    def test_ac10_resolve_class_cli_requires_developer_model_for_review(self):
        import subprocess
        script = Path(__file__).resolve().parents[1] / 'state/routing.py'
        result = subprocess.run(
            [sys.executable, str(script), 'resolve-class', 'opencode', 'reviewClasses', 'independent-reviewer'],
            cwd=self.root, text=True, capture_output=True,
            env={**os.environ, 'AGENT_FRAMEWORK_CONSUMER_ROOT': str(self.root)},
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn('REVIEW_PAIR_REQUIRED', result.stderr)

    def test_ac10_review_only_proposal_prefers_explicit_strong_reviewer(self):
        mapping = json.loads((self.root / '.opencode/routing.json').read_text())
        mapping['reviewClasses']['independent-reviewer']['candidates'].insert(
            0, {'model': 'one/cheap', 'provider': 'one', 'agent': 'reviewer'})
        (self.root / '.opencode/routing.json').write_text(json.dumps(mapping))
        lock = catalog.load_catalog(self.root)
        lock['harnesses']['opencode']['models'].append({
            **lock['harnesses']['opencode']['models'][2], 'id': 'one/cheap', 'costTier': 'ECONOMY',
            'reviewCapability': 'medium', 'metadataSource': 'configured',
        })
        lock['fingerprint'] = catalog.fingerprint(lock['harnesses'])
        catalog.write_catalog(self.root, lock)
        proposal = activity.create_proposal(self.root, activity.load_project_manifest(self.root), 'review', 'T1', None, 'opencode')
        reviewer = next(value for value in proposal['roles'] if value['role'] == 'reviewer')
        self.assertEqual('high', reviewer['recommended']['reviewCapability'])
        plan = activity.approve_proposal(self.root, proposal['proposalId'], [])
        selected = next(value for value in plan['roles'] if value['role'] == 'reviewer')
        self.assertNotIn('one/cheap', selected['approvedFallbacks'])

    def test_ac10_sync_orders_reviewers_by_explicit_metadata_and_drops_low(self):
        import runpy
        kit = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/agent-kit'))
        mapping = {'reviewClasses': {'independent-reviewer': {'candidates': [
            {'model': 'p/guess', 'provider': 'p', 'agent': 'a'},
            {'model': 'p/weak', 'provider': 'p', 'agent': 'b'},
            {'model': 'p/strong', 'provider': 'p', 'agent': 'c'},
        ]}}}
        models = [
            {'id': 'p/guess', 'reviewCapability': 'high', 'metadataSource': 'configured'},
            {'id': 'p/weak', 'reviewCapability': 'low', 'metadataSource': 'project-override'},
            {'id': 'p/strong', 'reviewCapability': 'high', 'metadataSource': 'project-override'},
        ]
        kit['order_by_project_metadata'](mapping, models)
        self.assertEqual(['p/strong', 'p/guess'], [value['model'] for value in mapping['reviewClasses']['independent-reviewer']['candidates']])
        only_low = {'reviewClasses': {'independent-reviewer': {'candidates': [
            {'model': 'p/weak', 'provider': 'p', 'agent': 'b'},
            {'model': 'q/strong', 'provider': 'q', 'agent': 'c'},
        ]}}}
        kit['order_by_project_metadata'](only_low, [*models, {'id': 'q/strong', 'reviewCapability': 'high', 'metadataSource': 'project-override'}])
        self.assertEqual({'p/weak', 'q/strong'}, {value['model'] for value in only_low['reviewClasses']['independent-reviewer']['candidates']})


if __name__ == '__main__':
    unittest.main()
