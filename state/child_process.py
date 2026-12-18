"""Bound a harness process group, including descendants, before releasing ownership."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import threading


def run(argv: list[str], timeout: int) -> int:
    process = subprocess.Popen(argv, start_new_session=True)
    def terminate(_signal, _frame):
        raise SystemExit(128 + _signal)
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, terminate)
    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def supervise(argv: list[str], root, timeout: int):
    previous = {}
    def terminate(signum, _frame):
        raise SystemExit(128 + signum)
    if threading.current_thread() is threading.main_thread():
        for signum in (signal.SIGTERM, signal.SIGHUP):
            previous[signum] = signal.signal(signum, terminate)
    process = subprocess.Popen([sys.executable, __file__, str(timeout), *argv], cwd=root,
                               env={**os.environ, "PWD": str(Path(root).resolve())},
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    try:
        stdout, stderr = process.communicate()
        return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
    except BaseException:
        process.terminate()
        process.communicate()
        raise
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[2:], int(sys.argv[1])))
