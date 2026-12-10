import json
from pathlib import Path
import subprocess
import threading
import unittest
from unittest.mock import patch

from tests.test_reliability_worktrees import WorktreeTests
from state import parallel, worktrees, state as state_tool


class ParallelExecutionTests(unittest.TestCase):
    setUp = WorktreeTests.setUp
    git = WorktreeTests.git

    def prepare(self):
        jobs, plans = [], {}
        for task, owned in [('T1', 'src/a'), ('T2', 'src/b')]:
            lease = worktrees.create(self.root, 'feature', task, owner='developer', run_id='run', scope=[owned])
            root = Path(lease['path'])
            feature = root / '.specs/features/feature'
            feature.mkdir(parents=True)
            (feature / 'tasks.md').write_text(
                f'### {task}: independent work\n**Complexity**: LOW\n**Risk**: LOW\n'
                f'**Parallelizable**: true\n**Conflicts**: none\n**Where**: `{owned}`\n')
            state = state_tool.default_state('feature')
            state['tasks'][task] = state_tool.default_task_state()
            (feature / 'state.json').write_text(json.dumps(state))
            job = {'root': str(root), 'plan': task, 'owner': 'developer', 'run': 'run'}
            jobs.append(job)
            plans[task] = {'feature': 'feature', 'task': task, 'roles': [{'role': 'developer'}]}
        return jobs, plans

    def test_two_workers_overlap_only_in_distinct_leased_roots(self):
        jobs, plans = self.prepare()
        barrier = threading.Barrier(2)
        original = parallel.subprocess.run
        def launch(argv, **kwargs):
            if argv[0] == 'git':
                return original(argv, **kwargs)
            barrier.wait(timeout=5)
            self.assertEqual(str(kwargs['cwd']), kwargs['env']['AGENT_FRAMEWORK_CONSUMER_ROOT'])
            return subprocess.CompletedProcess(argv, 0, json.dumps({'result': 'DONE'}), '')
        with patch.object(parallel.activity, 'load_plan', side_effect=lambda root, plan, **kw: plans[plan]), patch.object(parallel.subprocess, 'run', side_effect=launch):
            values = parallel.run_batch(jobs)
        self.assertEqual(2, len(values))
        self.assertTrue(all(item['execution']['result'] == 'DONE' for item in values))
        self.assertEqual(2, len(worktrees.inspect(self.root)))

    def test_wrong_lease_owner_blocks_all_children(self):
        jobs, plans = self.prepare()
        jobs[0]['owner'] = 'another'
        with patch.object(parallel.activity, 'load_plan', side_effect=lambda root, plan, **kw: plans[plan]):
            with self.assertRaisesRegex(ValueError, 'LEASE_REQUIRED'):
                parallel.run_batch(jobs)

    def test_capacity_is_bounded_before_inspection(self):
        with self.assertRaisesRegex(ValueError, 'CAPACITY'):
            parallel.run_batch([{}, {}, {}])


del WorktreeTests
