"""Codex review routing and permission contracts; no model is launched."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from state import activity, catalog, routing


class CodexReviewContractTests(unittest.TestCase):
    def test_native_model_observation_requires_matching_completed_read_only_turn(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw)
            thread = '01a2670c-3330-7a20-a511-6697701f818a'
            path = home / 'sessions/2026/12/11' / ('rollout-' + thread + '.jsonl')
            path.parent.mkdir(parents=True)
            report = '{"verdict":"PASS","findings":[],"evidence":["x:1"]}'
            output = '\n'.join(json.dumps(event) for event in [
                {'type': 'thread.started', 'thread_id': thread},
                {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': report}}])
            session = {'id': thread, 'cwd': str(self.root), 'source': 'exec', 'model_provider': 'openai'}
            context = {'turn_id': 'turn-one', 'cwd': str(self.root), 'model': 'gpt-6.2-sol',
                       'effort': 'medium', 'sandbox_policy': {'type': 'read-only'}}
            complete = {'type': 'task_complete', 'turn_id': 'turn-one', 'last_agent_message': report}
            def write(s=session, c=context, done=complete):
                path.write_text('\n'.join(json.dumps({'type': kind, 'payload': value}) for kind, value in [
                    ('session_meta', s), ('turn_context', c), ('event_msg', done)]))
            write()
            value = activity.codex_native_model_observation(output, self.root, native_home=home)
            self.assertEqual(value, {'model': 'gpt-6.2-sol', 'reasoningEffort': 'medium',
                                    'sandboxMode': 'read-only', 'source': 'codex-native-completed-turn', 'compactions': 0})
            path.write_text(path.read_text().rsplit('\n', 1)[0])
            with path.open('a') as data:
                data.write('\n' + json.dumps({'type':'compacted','payload':{'message':'private'}}))
                for n in (0, 22, 22, 37):
                    data.write('\n' + json.dumps({'type': 'event_msg', 'payload': {'type': 'token_count',
                        'info': {'total_token_usage': {'total_tokens': n}}}}))
                data.write('\n' + json.dumps({'type':'event_msg','payload':complete}))
                data.write('\n' + json.dumps({'type':'compacted','payload':{}}))
            measured = activity.codex_native_model_observation(output, self.root, native_home=home)
            self.assertEqual(measured['observedModelCalls'], 2)
            self.assertEqual(measured['compactions'], 1)
            self.assertNotIn('private', json.dumps(measured))
            write(c={**context, 'sandbox_policy': {'type': 'workspace-write'}})
            developer = activity.codex_native_model_observation(output, self.root, native_home=home, reviewer=False)
            self.assertEqual(developer['model'], context['model'])
            self.assertIsNone(activity.codex_native_model_observation(output, self.root, native_home=home))
            for s, c, done in [
                ({**session, 'model_provider': 'other'}, context, complete),
                (session, {**context, 'cwd': '/'}, complete),
                (session, {**context, 'sandbox_policy': {'type': 'workspace-write'}}, complete),
                (session, context, {**complete, 'turn_id': 'other'}),
                (session, context, {**complete, 'last_agent_message': 'unrelated'}),
                (session, context, {**complete, 'type': 'task_started'})]:
                write(s, c, done)
                self.assertIsNone(activity.codex_native_model_observation(output, self.root, native_home=home))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / '.agent-framework.toml').write_text(
            'harnesses = ["codex"]\norchestrator_model = "openai/gpt-5.6-sol"\n'
            '[provider]\ndefault = "openai"\nallowed = ["openai"]\nstrict = true\n'
        )
        directory = self.root / '.codex'
        directory.mkdir()
        mapping = {'schemaVersion': 1, 'modelClasses': {}, 'qaClasses': {},
                   'reviewPairs': {'gpt-6.1-sol': ['gpt-6.2-sol'], 'gpt-5.6-sol': ['gpt-5.6-terra']},
                   'reviewClasses': {'independent-reviewer': {'candidates': [
                       {'model': model, 'provider': 'openai', 'agent': 'reviewer'}
                       for model in ['gpt-5.6-terra', 'gpt-6.2-sol']]}}}
        (directory / 'routing.json').write_text(json.dumps(mapping))
        models = []
        for model, classes in [('gpt-5.6-sol', ['strong-coding']),
                               ('gpt-5.6-terra', ['balanced-coding']),
                               ('gpt-6.2-sol', ['balanced-coding'])]:
            capabilities = ['coding', 'reasoning', 'toolcall']
            models.append({'id': model, 'provider': 'openai', 'classes': classes,
                           'capabilities': capabilities, 'available': True,
                           'costUnknown': True, 'contextWindow': 200000,
                           **catalog.descriptor_fields(classes=classes, capabilities=capabilities, source='configured')})
        harnesses = {'codex': {'models': models, 'capabilities': catalog.HARNESS_CAPABILITIES['codex']}}
        catalog.write_catalog(self.root, {'schemaVersion': 1, 'harnesses': harnesses,
                                          'fingerprint': catalog.fingerprint(harnesses)})
        feature = self.root / '.specs/features/sample'
        feature.mkdir(parents=True)
        (feature / 'tasks.md').write_text(
            '### T13: review managed sync\n**Complexity**: LOW\n**Risk**: LOW\n'
            '**Owned paths**: `bin/agent-kit`\n**Done when**: existing installation is recoverable.\n')
        with patch.object(routing.state_tool, 'repository_root', return_value=self.root):
            routing.state_tool.save('sample', routing.state_tool.default_state('sample'))
            routing.command_sync('sample')
        self.env = patch.dict(os.environ, {'AGENT_FRAMEWORK_CONSUMER_ROOT': str(self.root)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def proposal(self, author='gpt-6.1-sol', manifest=None):
        kwargs = {} if author is None else {'developer_model': author}
        return activity.create_proposal(self.root, manifest or activity.load_project_manifest(self.root),
                                        'review', 'T13', None, 'codex', **kwargs)

    def plan(self):
        proposal = self.proposal('gpt-6.1-sol')
        return activity.approve_proposal(self.root, proposal['proposalId'], ['reviewer=gpt-6.2-sol'])

    def test_same_openai_control_model_alias_is_normalized_and_stays_locked(self):
        before = (self.root / '.agent-framework.toml').read_bytes()
        proposal = self.proposal()
        control = next(v for v in proposal['roles'] if v['role'] == 'orchestrator')
        self.assertEqual(control['recommended']['model'], 'gpt-5.6-sol')
        self.assertEqual(control['floor'], 'capability-first')
        self.assertTrue(control['locked'])
        with self.assertRaises(ValueError):
            activity.approve_proposal(self.root, proposal['proposalId'], ['orchestrator=gpt-6.2-sol'])
        self.assertEqual((self.root / '.agent-framework.toml').read_bytes(), before)

    def test_foreign_provider_alias_and_unavailable_exact_model_still_block(self):
        manifest = activity.load_project_manifest(self.root)
        manifest['orchestrator_model'] = 'other/gpt-5.6-sol'
        with self.assertRaisesRegex(ValueError, 'ORCHESTRATOR_UNAVAILABLE'):
            self.proposal(manifest=manifest)
        lock = catalog.load_catalog(self.root)
        next(v for v in lock['harnesses']['codex']['models'] if v['id'] == 'gpt-5.6-sol')['available'] = False
        lock['fingerprint'] = catalog.fingerprint(lock['harnesses'])
        catalog.write_catalog(self.root, lock)
        with self.assertRaisesRegex(ValueError, 'ORCHESTRATOR_UNAVAILABLE'):
            self.proposal()

    def test_author_bound_review_has_no_developer_and_only_authorized_reviewer(self):
        proposal = self.proposal('gpt-6.1-sol')
        self.assertEqual(proposal['developerModel'], 'gpt-6.1-sol')
        self.assertEqual({r['role'] for r in proposal['roles']}, {'orchestrator', 'reviewer'})
        reviewer = next(r for r in proposal['roles'] if r['role'] == 'reviewer')
        self.assertEqual([v['model'] for v in reviewer['alternatives'] if v['eligible']], ['gpt-6.2-sol'])
        plan = activity.approve_proposal(self.root, proposal['proposalId'], ['reviewer=gpt-6.2-sol'])
        self.assertEqual(plan['developerModel'], 'gpt-6.1-sol')
        contract = next(r for r in plan['roles'] if r['role'] == 'reviewer')
        self.assertEqual(contract['approvedFallbacks'], [])
        self.assertEqual(contract['fallbackOrder'], [])
        self.assertEqual(contract['sandboxMode'], 'read-only')

    def test_unapproved_author_cannot_inherit_another_developers_pair(self):
        with self.assertRaisesRegex(ValueError, 'REVIEW_PAIR_REQUIRED'):
            self.proposal('gpt-unknown-author')

    def test_codex_review_without_actual_author_fails_before_proposal(self):
        with self.assertRaisesRegex(ValueError, 'DEVELOPER_MODEL_REQUIRED'):
            self.proposal(author=None)

    def test_codex_reviewer_command_explicitly_enforces_read_only(self):
        route = {'harness': 'codex', 'agent': 'reviewer', 'role': 'reviewer',
                 'model': 'gpt-6.2-sol', 'provider': 'openai', 'reasoningEffort': 'medium'}
        with patch.object(activity.shutil, 'which', return_value='/fake/codex'):
            cmd = activity.execution_command(self.root, route, {})
        self.assertEqual(cmd[cmd.index('--sandbox') + 1], 'read-only')
        self.assertEqual(cmd[cmd.index('--model') + 1], 'gpt-6.2-sol')
        route['sandboxMode'] = 'workspace-write'
        with patch.object(activity.shutil, 'which', return_value='/fake/codex'):
            with self.assertRaisesRegex(ValueError, 'READ_ONLY'):
                activity.execution_command(self.root, route, {})

    def test_developer_command_keeps_existing_permission_behavior(self):
        route = {'harness': 'codex', 'agent': 'developer', 'role': 'developer',
                 'model': 'gpt-5.6-sol', 'provider': 'openai', 'reasoningEffort': 'low'}
        with patch.object(activity.shutil, 'which', return_value='/fake/codex'):
            cmd = activity.execution_command(self.root, route, {})
        self.assertNotIn('--sandbox', cmd)

    def test_real_dispatch_path_carries_read_only_and_returns_independent_report(self):
        plan = self.plan()
        text = json.dumps({'verdict': 'CHANGES_REQUESTED', 'findings': [
            {'severity': 'MAJOR', 'file': 'bin/agent-kit:1', 'issue': 'fixture finding'}],
            'evidence': ['bin/agent-kit:1 fixture evidence']})
        output = json.dumps({'effectiveModel': 'gpt-6.2-sol'}) + '\n' + json.dumps(
            {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text}})
        output += '\n' + json.dumps({'type': 'turn.completed', 'usage': {
            'input_tokens': 90, 'cached_input_tokens': 50, 'output_tokens': 12}})
        with patch.object(activity.shutil, 'which', return_value='/fake/codex'), patch.object(
                activity.child_process, 'supervise', return_value=subprocess.CompletedProcess([], 0, output, '')) as launch, patch.object(
                activity, 'codex_native_model_observation', return_value={'model': 'gpt-6.2-sol', 'reasoningEffort': 'medium', 'sandboxMode': 'read-only', 'source': 'codex-native-completed-turn', 'compactions': 0}):
            result = activity.run_dispatch(self.root, plan['planId'], 'reviewer')
        command = launch.call_args.args[0]
        self.assertEqual(command[command.index('--sandbox') + 1], 'read-only')
        payload = json.loads(command[-1].split('\n', 1)[1])['capsule']
        self.assertEqual(payload['role'], 'reviewer')
        self.assertEqual(payload['developerModel'], 'gpt-6.1-sol')
        self.assertEqual(payload['reviewContract']['mode'], 'fresh-independent-read-only')
        self.assertEqual(launch.call_count, 1)
        self.assertEqual(result['reviewerReport'], text)
        self.assertEqual(result['receipt']['modelVerification'], 'verified')

        receipt = result['receipt']
        self.assertGreaterEqual(receipt['childCpuMs'], 0)
        self.assertEqual((receipt['inputTokens'], receipt['outputTokens'], receipt['cacheTokens']), (40, 12, 50))

    def test_failed_attempt_keeps_real_usage_without_claiming_verified_model(self):
        plan = self.plan()
        output = json.dumps({'type': 'turn.completed', 'usage': {
            'input_tokens': 90, 'cached_input_tokens': 50, 'output_tokens': 12}})
        with patch.object(activity.shutil, 'which', return_value='/fake/codex'), patch.object(
                activity.child_process, 'supervise', return_value=subprocess.CompletedProcess([], 1, output, 'failed')):
            result = activity.run_dispatch(self.root, plan['planId'], 'reviewer')
        self.assertEqual(result['result'], 'FAIL')
        usage = activity.usage_report(self.root)['models']['unknown']
        self.assertEqual((usage['runs'], usage['inputTokens'], usage['outputTokens']), (1, 40, 12))

    def test_untrusted_top_level_model_marker_cannot_verify_reviewer(self):
        plan = self.plan()
        report = json.dumps({'verdict': 'PASS', 'findings': [], 'evidence': ['x:1']})
        message = json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': report}})
        marker = json.dumps({'effectiveModel': 'gpt-6.2-sol'})
        for stdout, stderr in [(marker + '\n' + message, ''), (message, marker)]:
            with patch.object(activity.shutil, 'which', return_value='/fake/codex'), patch.object(
                    activity.child_process, 'supervise', return_value=subprocess.CompletedProcess([], 0, stdout, stderr)), patch.object(
                    activity, 'codex_native_model_observation', return_value=None):
                result = activity.run_dispatch(self.root, plan['planId'], 'reviewer')
            self.assertEqual(result['kind'], 'UnverifiedReviewerModel')
            self.assertEqual(result['receipt']['modelVerification'], 'unverified')

    def test_dispatch_refuses_missing_read_only_before_calling_model(self):
        plan = self.plan()
        with patch.object(activity, 'execution_command', return_value=['/fake/codex', 'exec', 'payload']), patch.object(
                activity.child_process, 'supervise') as launch:
            with self.assertRaisesRegex(ValueError, 'READ_ONLY'):
                activity.run_dispatch(self.root, plan['planId'], 'reviewer')
        launch.assert_not_called()

    def test_zero_exit_without_valid_review_never_records_done(self):
        plan = self.plan()
        invalid = [None, 'prose only', '{broken', json.dumps({'verdict': 'PASS'}),
                   json.dumps({'verdict': 'CHANGES_REQUESTED', 'findings': [], 'evidence': ['x:1']}),
                   json.dumps({'verdict': 'PASS', 'findings': [
                       {'severity': 'MAJOR', 'file': 'x:1', 'issue': 'blocking'}], 'evidence': ['x:1']})]
        for report in invalid:
            with self.subTest(report=report):
                output = json.dumps({'effectiveModel': 'gpt-6.2-sol'})
                if report is not None:
                    output += '\n' + json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': report}})
                with patch.object(activity.shutil, 'which', return_value='/fake/codex'), patch.object(
                        activity.child_process, 'supervise', return_value=subprocess.CompletedProcess([], 0, output, '')):
                    result = activity.run_dispatch(self.root, plan['planId'], 'reviewer')
                self.assertEqual(result['kind'], 'InvalidReviewerReport')
                self.assertEqual(result['result'], 'FAIL')
                self.assertEqual(result['receipt']['result'], 'FAIL')

    def test_valid_review_with_no_runtime_model_evidence_remains_blocked(self):
        plan = self.plan()
        report = json.dumps({'verdict': 'PASS', 'findings': [], 'evidence': ['x:1 inspected']})
        output = json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': report}})
        with patch.object(activity.shutil, 'which', return_value='/fake/codex'), patch.object(
                activity.child_process, 'supervise', return_value=subprocess.CompletedProcess([], 0, output, '')):
            result = activity.run_dispatch(self.root, plan['planId'], 'reviewer')
        self.assertEqual(result['kind'], 'UnverifiedReviewerModel')
        self.assertEqual(result['result'], 'BLOCKED')
        self.assertEqual(result['receipt']['modelVerification'], 'unverified')


if __name__ == '__main__':
    unittest.main()
