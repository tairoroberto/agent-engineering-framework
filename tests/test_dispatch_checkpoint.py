import json
import os
import subprocess
import unittest
from unittest.mock import patch

from tests.test_execution_policy import ExecutionPolicyTests
from tests.test_reliability import GateExecutionTests
from state import activity


class DispatchCheckpointTests(unittest.TestCase):
    setUp = ExecutionPolicyTests.setUp
    sync_state = ExecutionPolicyTests.sync_state
    proposal = ExecutionPolicyTests.proposal
    plan = ExecutionPolicyTests.plan

    def configure(self):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality]\ndispatch_checkpoint = "ready"\n'
                        '[quality.checkpoints.ready]\ngates = ["unit"]\n')

    def dispatch(self, checkpoint, *, role='developer', dry_run=False):
        plan = self.plan()
        model = next(item['model'] for item in plan['roles'] if item['role'] == role)
        completed = subprocess.CompletedProcess([], 0, json.dumps({'effectiveModel': model}), '')
        with patch.object(activity, 'execution_command', return_value=['/fake/opencode', 'payload']), patch.object(
            activity, 'current_context_capsule', return_value={}
        ), patch.object(activity.child_process, 'supervise', return_value=completed), patch.object(
            activity, 'run_dispatch_checkpoint', return_value=checkpoint
        ) as gate:
            with patch.dict(os.environ, {'AGENT_FRAMEWORK_CONSUMER_ROOT': str(self.root)}):
                result = activity.run_dispatch(self.root, plan['planId'], role, dry_run=dry_run)
        return result, gate

    def test_developer_runs_checkpoint_and_reports_review_pending(self):
        self.configure()
        result, gate = self.dispatch({'result': 'PASS', 'gateIds': ['T1-unit-1']})
        gate.assert_called_once()
        self.assertEqual('DONE', result['result'])
        self.assertEqual('independent-review', result['next'])
        self.assertEqual(['T1-unit-1'], result['receipt']['gates'])

    def test_failed_gate_is_not_successful_dispatch(self):
        self.configure()
        result, gate = self.dispatch({'result': 'FAIL', 'failedGate': 'unit', 'gateIds': ['T1-unit-1']})
        self.assertEqual('TaskCheckpointFailed', result['kind'])
        self.assertEqual('FAIL', result['result'])
        self.assertEqual('FAIL', result['receipt']['result'])

    def test_dry_run_and_reviewer_do_not_execute_checkpoint(self):
        self.configure()
        for role, dry_run in [('developer', True), ('reviewer', False)]:
            with self.subTest(role=role):
                result, gate = self.dispatch({'result': 'PASS'}, role=role, dry_run=dry_run)
                gate.assert_not_called()

    def test_opencode_review_requires_native_identity_and_structured_evidence(self):
        plan = self.plan()
        route = next(r for r in plan['roles'] if r['role'] == 'reviewer')
        report = json.dumps({'verdict':'PASS','findings':[], 'evidence':['answer.py:2']})
        for model, reply, kind in [(None, report, 'UnverifiedReviewerModel'),
                                   ('wrong/model', report, 'MODEL_MISMATCH'),
                                   (route['model'], 'PASS', 'InvalidReviewerReport'),
                                   (route['model'], report, 'DispatchCompleted')]:
            with self.subTest(kind=kind), patch.object(activity, 'execution_command', return_value=['fake', 'payload']), patch.object(
                activity.child_process, 'supervise', return_value=subprocess.CompletedProcess([], 0, json.dumps({'effectiveModel': route['model']}), '')
            ), patch.object(activity.opencode_observation, 'observe_output', return_value=({'effectiveModel': model}, reply)):
                result = activity.run_dispatch(self.root, plan['planId'], 'reviewer')
                self.assertEqual(kind, result['kind'])
                self.assertEqual(result['result'] == 'DONE', kind == 'DispatchCompleted')

    def test_unconfigured_consumer_keeps_existing_behavior(self):
        result, gate = self.dispatch({'result': 'PASS'})
        gate.assert_not_called()
        self.assertEqual('DispatchCompleted', result['kind'])

    def test_checkpoint_exception_is_blocked_not_done(self):
        self.configure()
        with patch.object(activity.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', 'NO_PROGRESS')):
            value = activity.run_dispatch_checkpoint(self.root, {'feature': 'sample', 'task': 'T1'}, 'ready')
        self.assertEqual('BLOCKED', value['result'])

    def test_cli_json_after_diagnostics_is_parsed(self):
        output = 'gate T1-unit = PASS\ndeveloper closure = VERIFIED\n{\n"result": "PASS", "gateIds": ["T1-unit"]\n}'
        with patch.object(activity.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, output, '')) as launch:
            value = activity.run_dispatch_checkpoint(self.root, {'feature': 'sample', 'task': 'T1'}, 'ready')
        self.assertEqual('PASS', value['result'])
        self.assertNotIn('timeout', launch.call_args.kwargs)

    def test_invalid_checkpoint_table_blocks_before_child(self):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality]\ndispatch_checkpoint = "ready"\ncheckpoints = []\n')
        plan = self.plan()
        with patch.object(activity, 'execution_command') as launch:
            with self.assertRaisesRegex(ValueError, 'DISPATCH_CHECKPOINT_INVALID'):
                activity.run_dispatch(self.root, plan['planId'], 'developer')
        launch.assert_not_called()

    def test_developer_contract_mutation_prevents_checkpoint(self):
        self.configure()
        plan = self.plan()
        model = next(item['model'] for item in plan['roles'] if item['role'] == 'developer')
        def mutate(*args, **kwargs):
            path = self.root / '.agent-framework.toml'
            path.write_text(path.read_text() + '\n# changed after approval\n')
            return subprocess.CompletedProcess([], 0, json.dumps({'effectiveModel': model}), '')
        with patch.object(activity, 'execution_command', return_value=['/fake/opencode', 'payload']), patch.object(
            activity, 'current_context_capsule', return_value={}
        ), patch.object(activity.child_process, 'supervise', side_effect=mutate), patch.object(activity, 'run_dispatch_checkpoint') as gate:
            with self.assertRaisesRegex(ValueError, 'PLAN_STALE'):
                activity.run_dispatch(self.root, plan['planId'], 'developer')
        gate.assert_not_called()

    def test_dotted_checkpoint_name_blocks_before_child(self):
        self.configure()
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text().replace('"ready"', '"ready.v1"').replace('[quality.checkpoints.ready]', '[quality.checkpoints."ready.v1"]'))
        plan = self.plan()
        with patch.object(activity, 'execution_command') as launch:
            with self.assertRaisesRegex(ValueError, 'DISPATCH_CHECKPOINT_INVALID'):
                activity.run_dispatch(self.root, plan['planId'], 'developer')
        launch.assert_not_called()


class CheckpointCliIntegrationTests(unittest.TestCase):
    setUp = GateExecutionTests.setUp
    configure = GateExecutionTests.configure

    def test_real_checkpoint_cli_records_closure_and_recovery(self):
        self.configure()
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality.checkpoints.ready]\ngates = ["check"]\n')
        value = activity.run_dispatch_checkpoint(self.root, {'feature': 'example', 'task': 'T1'}, 'ready')
        self.assertEqual('PASS', value['result'])
        state = json.loads((self.root / '.specs/features/example/state.json').read_text())
        self.assertEqual('gates', state['tasks']['T1']['status'])
        self.assertEqual(['independent-review'], state['checkpoint']['pendingActions'])


del ExecutionPolicyTests, GateExecutionTests
