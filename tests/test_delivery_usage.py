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

    def test_delivery_counts_rework_once_and_requires_matching_acceptance(self):
        self.event.update(at='2026-12-18T10:00:00+00:00', inputTokens=10, outputTokens=2, cacheTokens=8,
                          processMs=5, observedModelCalls=2, costMicrounits=7)
        self.write(dict(result='FAIL',processMs=None,costMicrounits=None,observedModelCalls=None), dict(gates=['unit'],result='FAIL'), dict(role='reviewer'),
                   dict(gates=['unit']), dict(role='qa'), dict(role='reviewer'),
                   dict(at='2026-12-18T11:00:00+00:00'))
        path = self.root / '.specs/features/a/state.json'
        path.parent.mkdir(parents=True)
        metric = {**self.event, 'agent':'developer'}
        path.with_name('metrics.jsonl').write_text(json.dumps(metric)+'\n')
        closure = dict(sourceFingerprint='a'*64, status='VERIFIED', gateIds=['unit'], at=self.event['at'])
        task = dict(status='reviewing', complexity='MEDIUM', risk='MEDIUM',
                    convergence={'developerClosure':closure})
        review = dict(result='PASS', sourceFingerprint='a'*64, at='2026-12-18T10:01:00+00:00',task='T1',role='reviewer')
        state = dict(created='2026-12-18T09:59:00+00:00', tasks={'T1':task},
                     gates={'unit':dict(durationMs=19,task='T1',result='PASS',role='developer',sourceFingerprint='a'*64),
                            'reviewer-T1':review})
        def deliveries():
            path.write_text(json.dumps(state))
            return activity.usage_report(self.root)['acceptedDeliveries']
        self.assertEqual(deliveries(), {})
        task['status'] = 'passed'
        row = deliveries()['a/T1']
        self.assertEqual((row['validationMs'], row['validationSamples']), (19, 1))
        self.assertEqual((row['processMs'], row['processSamples']), (25, 5))
        self.assertEqual((row['observedModelCalls'], row['modelCallSamples']), (10, 5))
        self.assertEqual(row['costSamples'], 5)
        self.assertIsNone(row['costMicrounits'])
        self.assertIsNone(row['elapsedMs'])
        self.assertIsNone(row['firstReviewPassed'])
        self.assertIsNone(row['humanInterventions'])
        self.assertIsNone(row['childCpuMs'])
        self.assertIsNone(row['fixRounds'])
        state['metrics'] = {'tasks':{'T1':{'reviewRounds':2,'fixRounds':1}}}
        closure['requiredGates'] = ['focused-tests','integration']
        state['gates']['unit']['kind'] = 'focused-tests'
        quality = deliveries()['a/T1']
        self.assertIs(quality['firstReviewPassed'], False)
        self.assertEqual(quality['fixRounds'], 1)
        self.assertEqual((quality['verifiedChecks'],quality['requiredChecks']), (2,3))
        del state['metrics']['tasks']['T1']['fixRounds']
        self.assertIsNone(deliveries()['a/T1']['fixRounds'])
        state['metrics']['tasks']['T1'] = {'reviewRounds':1}
        quality = deliveries()['a/T1']
        self.assertIs(quality['firstReviewPassed'], True)
        self.assertEqual(quality['fixRounds'], 0)
        original = self.path.read_text()
        rows = [dict(json.loads(line), startedAt="2026-12-18T09:59:45+00:00",
                     costMicrounits=0) for line in original.splitlines()]
        rows[0].update(childCpuMs=5, observation={'repeatedLookups':3,'prompt':'private'})
        rows[1].update(childCpuMs=7, observation={'compactions':0})
        rows[2].update(observation={'compactions':1,'repeatedLookups':-1})
        state['metrics']['tasks']['T1'].update(humanInterventions=2, resumptions=1, conflicts=0)
        self.path.write_text("".join(json.dumps(event) + "\n" for event in rows))
        path.with_name("metrics.jsonl").write_text("")
        complete = deliveries()["a/T1"]
        self.assertEqual(complete["elapsedMs"], 75000)
        self.assertEqual(complete["costMicrounits"], 0)
        self.assertEqual((complete['childCpuMs'],complete['childCpuMsSamples']), (12,2))
        self.assertEqual((complete['repeatedLookups'],complete['repeatedLookupsSamples']), (3,1))
        self.assertEqual((complete['compactions'],complete['compactionsSamples']), (1,2))
        self.assertEqual((complete['humanInterventions'],complete['resumptions'],complete['conflicts']), (2,1,0))
        self.assertNotIn('private', json.dumps(complete))
        self.path.write_text(original)
        self.assertEqual(row['sourceFingerprint'], closure['sourceFingerprint'])
        self.assertEqual((row['runs'], row['processedTokens']), (6,120))
        self.assertEqual(row['attemptsByRole'], {'developer':3,'reviewer':2,'qa':1})
        review['sourceFingerprint'] = 'b'*64
        self.assertEqual(deliveries(), {})
        task.update(complexity='LOW', risk='LOW', requiredVerification=['focused-tests'])
        state['gates']['unit'].update(kind='focused-tests',manifestFingerprint='b'*64)
        closure['manifestFingerprint'] = 'b'*64
        self.assertEqual(deliveries()['a/T1']['runs'], 4)
        self.assertIsNone(deliveries()['a/T1']['firstReviewPassed'])
        closure['gateIds'] = ['missing']
        self.assertEqual(deliveries(), {})

    def test_observed_quality_excludes_unrelated_and_inconclusive_results(self):
        state_tool = routing.state_tool
        task = dict(status='passed', requiredVerification=['ac-1','ac-2','ac-1','focused-tests'])
        state = dict(schemaVersion=2, tasks={'T1':task}, gates={})
        state_tool.track_task_evidence(state, {})
        self.assertEqual(state['metrics']['tasks']['T1']['reopenings'], 0)
        for status in ('implementing', 'fixing', 'passed'):
            previous = json.loads(json.dumps(state))
            task['status'] = status
            state_tool.track_task_evidence(state, previous)
        self.assertEqual(state['metrics']['tasks']['T1']['reopenings'], 1)
        end = state_tool.evidence_time('2026-12-18T11:00:00+00:00')
        def gate(i, code, **changes):
            item = dict(task='T1', kind='focused-tests', role='developer', outcome='EXITED',
                        exitCode=code, result='PASS' if code == 0 else 'FAIL',
                        configurationFingerprint='a'*64, sourceFingerprint=str(i)*64,
                        at=f'2026-12-18T10:00:0{i}+00:00', criteria=['ac-1','ac-9'])
            state['gates'][str(i)] = {**item, **changes}
        gate(1, 0)
        gate(2, 1, configurationFingerprint='b'*64)
        gate(3, 1, outcome='TIMEOUT')
        gate(4, 1, task='T2')
        gate(5, 1)
        gate(6, 1)
        gate(7, 0)
        gate(8, 1, at='2026-12-18T12:00:00+00:00')
        task['convergence'] = {'developerClosure':{'requiredCriteria':['ac-1','ac-2']}}
        task['requiredVerification'].append('ac-3')
        gate(9, 1, sourceFingerprint='7'*64)
        result = activity.measured_test_quality(state, 'T1', {'7'}, end)
        self.assertEqual((result['testRegressions'], result['passingBaselines']), (1, 1))
        self.assertEqual((result['verifiedCriteria'], result['requiredCriteria']), (1, 2))
        state['gates']['7']['result'] = 'SKIP'
        self.assertEqual(activity.measured_test_quality(state,'T1',{'7'},end)['verifiedCriteria'], 0)
        self.assertNotIn('ac-9', json.dumps(result))

    def test_usage_does_not_echo_private_values_in_group_names_or_observations(self):
        sid = 'ses_abcdef1234567890'
        uid = '01a2670c-3330-7a20-a511-6697701f818a'
        private = 'prompt do cliente'
        key = 'sk-' + 'a'*45
        self.write(dict(feature=sid, task=private, model=key, provider=uid, role=private),
                   dict(model='fixture/model', observation=dict(sessionID=sid, prompt=private, repeatedLookups=3)),
                   dict(model='openai/'+uid, feature=uid, role=sid, provider='vendor_'+key))
        report = activity.usage_report(self.root)
        for value in (sid, uid, private, key):
            self.assertNotIn(value, json.dumps(report))
        self.assertEqual(report['models']['fixture/model']['runs'], 1)
        self.assertEqual(report['models']['unknown']['runs'], 2)
