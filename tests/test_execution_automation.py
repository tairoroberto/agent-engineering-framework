import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_reliability import GateExecutionTests
from tests.test_execution_policy import ExecutionPolicyTests
from state import activity, automation, lifecycle, parallel


class FixReservationTests(unittest.TestCase):
    setUp = GateExecutionTests.setUp

    def test_limit_survives_reload_and_never_approves_task(self):
        for attempt in range(1, 4):
            value = automation.reserve_fix('example', 'T1', 'plan', 3)
            self.assertEqual(attempt, value['attempt'])
        self.assertEqual('BLOCKED', automation.reserve_fix('example', 'T1', 'plan', 3)['result'])
        state = automation.state_tool.load('example')
        self.assertEqual('human_escalation', state['phase'])
        self.assertNotEqual('passed', state['tasks']['T1']['status'])

    def test_lifecycle_checkpoint_preserves_artifacts_and_detects_changes(self):
        (self.root / '.agent-framework.toml').write_text(
            '[lifecycle]\nenabled = true\nfeature = "example"\ntask = "T1"\nscope = ["source.txt"]\n')
        value = lifecycle.handle(self.root, 'before-compact')
        self.assertEqual('CHECKPOINTED', value['result'])
        self.assertTrue(any('spec.md' in ref for ref in value['references']))
        self.assertEqual('READY', lifecycle.handle(self.root, 'resume')['status'])
        self.source.write_text('keep uncommitted changes\n')
        self.assertEqual('SOURCE_CHANGED', lifecycle.handle(self.root, 'resume')['status'])
        self.assertNotIn('session', json.dumps(automation.state_tool.load('example')))

    def test_lifecycle_preserves_review_and_detects_changes_before_stop(self):
        from state import execution
        (self.root / '.agent-framework.toml').write_text(
            '[lifecycle]\nenabled = true\nfeature = "example"\ntask = "T1"\nscope = ["source.txt"]\n')
        original = execution.checkpoint(self.root, 'example', 'T1', ['source.txt'], ['independent-review'])
        lifecycle.handle(self.root, 'before-compact')
        self.assertEqual(lifecycle.handle(self.root, 'resume')['checkpoint'], original)
        manifest = self.root / '.agent-framework.toml'
        manifest.write_text(manifest.read_text().replace('T1', 'T2'))
        for event in ('resume', 'before-stop', 'checkpoint'):
            with self.assertRaisesRegex(ValueError, 'CHECKPOINT_MISMATCH'):
                lifecycle.handle(self.root, event)
        manifest.write_text(manifest.read_text().replace('T2', 'T1'))
        self.source.write_text('edit after tests')
        self.assertEqual(lifecycle.handle(self.root, 'before-stop')['status'], 'SOURCE_CHANGED')
        self.assertEqual(lifecycle.handle(self.root, 'resume')['checkpoint'], original)

    def test_lifecycle_switches_after_completed_checkpoint(self):
        state = automation.state_tool.load('example')
        state['tasks']['T1']['status'] = 'passed'
        state['tasks']['T2'] = automation.state_tool.default_task_state()
        automation.state_tool.save('example', state)
        manifest = self.root / '.agent-framework.toml'
        manifest.write_text('[lifecycle]\nenabled = true\nfeature = "example"\ntask = "T1"\nscope = ["source.txt"]\n')
        lifecycle.handle(self.root, 'before-compact')
        self.assertEqual(lifecycle.handle(self.root, 'resume')['checkpoint']['pendingActions'], [])
        (self.root / '.agent-framework.toml').write_text(
            '[lifecycle]\nenabled = true\nfeature = "example"\ntask = "T2"\nscope = ["source.txt"]\n')
        with self.assertRaisesRegex(ValueError, 'CHECKPOINT_MISMATCH'):
            lifecycle.handle(self.root, 'resume')
        lifecycle.handle(self.root, 'before-stop')
        self.assertEqual(lifecycle.handle(self.root, 'resume')['checkpoint']['task'], 'T2')

    def test_invalid_counter_never_grants_reservation(self):
        state = automation.state_tool.load('example')
        state['metrics']['tasks']['T1'] = {'automaticFixAttempts': float('nan')}
        automation.state_tool.save('example', state)
        self.assertEqual('INVALID_FIX_COUNTER', automation.reserve_fix('example', 'T1', 'plan', 3)['reason'])


class AutocorrectionDispatchTests(unittest.TestCase):
    setUp = ExecutionPolicyTests.setUp
    sync_state = ExecutionPolicyTests.sync_state
    proposal = ExecutionPolicyTests.proposal
    plan = ExecutionPolicyTests.plan

    def test_failed_checkpoint_reenters_only_approved_plan(self):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality]\ndispatch_checkpoint = "ready"\n'
                        '[quality.autocorrect]\nenabled = true\nmax_attempts = 3\n')
        failure = {'kind': 'TaskCheckpointFailed', 'result': 'FAIL'}
        with patch.object(activity, '_run_dispatch', side_effect=[failure, {'kind': 'DispatchCompleted', 'result': 'DONE'}]) as run, patch.object(
            activity, 'load_plan', return_value={'feature': 'sample', 'task': 'T1'}
        ), patch.object(automation, 'reserve', return_value={'result': 'RESERVED', 'attempt': 1}) as reserve:
            value = activity.run_dispatch(self.root, 'approved-plan', 'developer')
        self.assertEqual('DONE', value['result'])
        self.assertEqual(2, run.call_count)
        self.assertEqual('approved-plan', reserve.call_args.args[3])

    def test_external_failure_never_consumes_fix_budget(self):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality]\ndispatch_checkpoint = "ready"\n'
                        '[quality.autocorrect]\nenabled = true\n')
        with patch.object(activity, '_run_dispatch', return_value={'kind': 'TaskCheckpointFailed', 'result': 'BLOCKED'}), patch.object(
            activity, 'load_plan', return_value={'feature': 'sample', 'task': 'T1'}
        ), patch.object(automation, 'reserve') as reserve:
            activity.run_dispatch(self.root, 'plan', 'developer')
        reserve.assert_not_called()

    def test_reservation_exhaustion_stops_without_another_writer(self):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality]\ndispatch_checkpoint = "ready"\n'
                        '[quality.autocorrect]\nenabled = true\n')
        with patch.object(activity, '_run_dispatch', return_value={'kind': 'TaskCheckpointFailed', 'result': 'FAIL'}) as run, patch.object(
            activity, 'load_plan', return_value={'feature': 'sample', 'task': 'T1'}
        ), patch.object(automation, 'reserve', return_value={'result': 'BLOCKED'}):
            self.assertEqual('BLOCKED', activity.run_dispatch(self.root, 'plan', 'developer')['result'])
        self.assertEqual(1, run.call_count)

    def test_failed_launch_cannot_be_repeated_under_same_approval(self):
        path = self.root / '.agent-framework.toml'
        path.write_text(path.read_text() + '\n[quality]\ndispatch_checkpoint = "ready"\n'
                        '[quality.autocorrect]\nenabled = true\n')
        with patch.object(activity, '_run_dispatch', return_value={'kind': 'DispatchFailure', 'result': 'FAIL'}) as run, patch.object(
            activity, 'load_plan', return_value={'feature': 'sample', 'task': 'T1'}):
            activity.run_dispatch(self.root, 'plan', 'developer')
            self.assertEqual('BLOCKED', activity.run_dispatch(self.root, 'plan', 'developer')['result'])
        self.assertEqual(1, run.call_count)


del GateExecutionTests, ExecutionPolicyTests
