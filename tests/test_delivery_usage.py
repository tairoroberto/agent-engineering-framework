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
