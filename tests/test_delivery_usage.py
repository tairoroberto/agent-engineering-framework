import json
import tempfile
import unittest
from pathlib import Path
from state import activity, routing


class DeliveryUsageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / activity.RECEIPTS
        self.path.parent.mkdir(parents=True)
        self.event = dict(feature='a', task='T1', harness='codex', role='developer',
                          model='m', modelClass='c', result='DONE', at='now')

    def write(self, *rows):
        self.path.write_text(''.join(json.dumps({**self.event, **row}) + '\n' for row in rows))

    def test_partial_samples_do_not_discount_model(self):
        self.write(dict(inputTokens=900, outputTokens=100), {}, {})
        estimate = activity.estimate_for(self.root, 'codex', 'm', 'c', 'developer')
        self.assertEqual((estimate['tokens'], estimate['samples']), (1000, 1))
        history = routing.metric_history(self.root, 'codex', 'c')
        self.assertEqual(routing.candidate_rank({'model':'m'}, history, 0)[2], 1000)

    def test_count_retries_but_skip_developer_projection(self):
        row = dict(inputTokens=100, outputTokens=5, cacheTokens=75, costMicrounits=2)
        self.write(row, row, dict(role='reviewer'), dict(row, feature='b'))
        metric = self.root / '.specs/features/a/metrics.jsonl'
        metric.parent.mkdir(parents=True)
        metric.write_text(json.dumps({**self.event, **row}) + '\n')
        report = activity.usage_report(self.root)
        task = report['tasks']['a/T1']
        self.assertEqual((task['runs'], task['tokenSamples'], task['costSamples']), (3, 2, 2))
        self.assertEqual((task['inputTokens'], task['outputTokens'], task['cacheTokens'], task['costMicrounits']), (200, 10, 150, 4))
        self.assertEqual(report['tasks']['b/T1']['runs'], 1)
        self.assertTrue(report['tokensUnknown'])

    def test_codex_usage_excludes_cache_and_ignores_message_content(self):
        events = [{'type':'item.completed', 'usage':{'input_tokens':999}},
                  {'type':'turn.completed','usage':{'input_tokens':120,'cached_input_tokens':80,'output_tokens':7}}]
        stream = '\n'.join(map(json.dumps, events))
        self.assertEqual(activity.dispatch_tokens('codex', stream, None), (40, 7, 80))
        events[-1]['usage']['cached_input_tokens'] = 121
        self.assertEqual(activity.dispatch_tokens('codex', json.dumps(events[-1]), None), (None, None, None))

    def test_opencode_uses_observed_steps(self):
        from state import opencode_observation
        step = json.dumps({'type':'step_finish','part':{'tokens':{'input':3,'output':2,'cache':{'read':8}}}})
        observation, _ = opencode_observation.observe_output(step + '\n' + step)
        self.assertEqual(activity.dispatch_tokens('opencode', '', observation), (6, 4, 16))
        self.assertEqual(activity.dispatch_tokens('codex', 'bad', None), (None, None, None))
        partial, _ = opencode_observation.observe_output(step + '\n' + json.dumps(
            {'type':'step_finish','part':{'tokens':{'input':3}}}))
        self.assertEqual(activity.dispatch_tokens('opencode', '', partial), (6, None, None))

    def test_processed_tokens_follow_native_counter_semantics(self):
        self.write(dict(inputTokens=40, outputTokens=10, cacheTokens=20, reasoningTokens=4),
                   dict(harness="opencode", inputTokens=40, outputTokens=10, cacheTokens=20,
                        reasoningTokens=4, cacheWriteTokens=3),
                   dict(harness="opencode", inputTokens=40, outputTokens=10))
        task = activity.usage_report(self.root)["tasks"]["a/T1"]
        self.assertEqual(task["processedTokens"], 70 + 77)
        self.assertEqual(task["processedSamples"], 2)
        self.assertEqual(task["runs"], 3)
