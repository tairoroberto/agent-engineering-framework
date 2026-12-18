import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from state import child_process


class ChildProcessTests(unittest.TestCase):
    def test_subprocess_pwd_matches_consumer(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw).resolve()
            result = child_process.supervise([sys.executable, '-c', 'import os; print(os.environ["PWD"])'], root, 5)
            self.assertEqual(str(root), result.stdout.strip())

    def test_timeout_returns_failure_and_reaps(self):
        value = child_process.supervise([sys.executable, '-c', 'import time; time.sleep(10)'], Path.cwd(), 1)
        self.assertEqual(124, value.returncode)

    def test_outer_termination_waits_for_harness_cleanup(self):
        with tempfile.TemporaryDirectory() as raw:
            pid_path = Path(raw) / 'pid'
            child_code = f'import os,time; from pathlib import Path; Path({str(pid_path)!r}).write_text(str(os.getpid())); time.sleep(30)'
            outer_code = f'from state.child_process import supervise; import sys; from pathlib import Path; supervise([sys.executable, "-c", {child_code!r}], Path.cwd(), 30)'
            outer = subprocess.Popen([sys.executable, '-c', outer_code])
            try:
                until = time.monotonic() + 10
                while not pid_path.exists() and time.monotonic() < until:
                    time.sleep(.02)
                self.assertTrue(pid_path.exists())
                child = int(pid_path.read_text())
                outer.terminate()
                outer.wait(timeout=10)
                with self.assertRaises(ProcessLookupError):
                    os.kill(child, 0)
            finally:
                if outer.poll() is None:
                    outer.terminate()
                    outer.wait(timeout=10)
