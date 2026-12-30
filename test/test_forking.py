"""Test the forking worker"""

# Internal imports
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import warnings

from common import REDIS_DB, REDIS_HOST, REDIS_PORT, REDIS_URL, TestQless

# The stuff we're actually testing
from qless.workers import Worker
from qless.workers.forking import ForkingWorker


def _run_in_background(worker):
    """Runs the worker, suppressing its non-main-thread fork() warning, which
    doesn't apply to the real single-threaded qless-py-worker entrypoint"""
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message=r'.*fork\(\) may lead to deadlocks.*', category=DeprecationWarning)
        worker.run()


class Foo:
    """Dummy class"""

    @staticmethod
    def foo(job):
        """Fall on your sword!"""
        os.kill(os.getpid(), signal.SIGKILL)


class CWD:
    """Completes with our current working directory"""

    @staticmethod
    def foo(job):
        """Puts your current working directory in the job data"""
        job.data['cwd'] = os.getcwd()
        job.complete()
        os.kill(os.getpid(), signal.SIGKILL)


class Slow:
    """Takes a while to complete"""

    @staticmethod
    def foo(job):
        """Outlive the signal that's sent once we're running"""
        time.sleep(1)
        job.complete()


class PatchedForkingWorker(ForkingWorker):
    """A forking worker that doesn't register signal handlers"""

    def signals(self, signals=()):
        """Do not actually register signal handlers"""


class TestWorker(TestQless):
    """Test the worker"""

    def setUp(self):
        TestQless.setUp(self)
        self.worker = PatchedForkingWorker(['foo'], self.client, workers=1, interval=1)
        self.queue = self.client.queues['foo']
        self.thread = None

    def tearDown(self):
        if self.thread:
            self.thread.join()
        TestQless.tearDown(self)

    def test_respawn(self):
        """It respawns workers as needed"""
        self.thread = threading.Thread(target=_run_in_background, args=(self.worker,))
        self.thread.start()
        time.sleep(0.1)
        original = set(self.worker.sandboxes)
        self.queue.put(Foo, {})
        deadline = time.time() + 5
        while (not self.worker.sandboxes or set(self.worker.sandboxes) == original) and time.time() < deadline:
            time.sleep(0.01)
        self.worker.shutdown = True
        self.assertEqual(len(self.worker.sandboxes), 1)
        self.assertNotEqual(set(self.worker.sandboxes), original)
        self.queue.put(Foo, {})
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def test_quit(self):
        """Finishes running jobs, but doesn't wait for idle workers to poll again"""
        jid = self.queue.put(Slow, {})
        with tempfile.TemporaryDirectory() as workdir:
            args = ['--host', REDIS_URL, '--path', os.path.dirname(__file__), '--workdir', workdir, '--queue', 'foo', '--workers', '2', '--interval', '60']
            # Importing this module in the worker mustn't start another container
            env = {**os.environ, 'REDIS_HOST': REDIS_HOST, 'REDIS_PORT': str(REDIS_PORT), 'REDIS_DB': str(REDIS_DB)}
            process = subprocess.Popen([sys.executable, '-m', 'qless.cli', *args], env=env)
            try:
                deadline = time.time() + 10
                while self.client.jobs[jid].state != 'running' and time.time() < deadline:
                    time.sleep(0.01)
                self.assertEqual(self.client.jobs[jid].state, 'running')
                process.send_signal(signal.SIGQUIT)
                self.assertEqual(process.wait(10), 0)
            finally:
                process.terminate()
                process.wait()
        self.assertEqual(self.client.jobs[jid].state, 'complete')

    def test_stop_missing(self):
        """Forgets workers that can't be waited for"""
        # We aren't our own child, so waiting fails
        self.worker.sandboxes = {os.getpid(): 'sandbox'}
        self.worker.stop(0)
        self.assertEqual(self.worker.sandboxes, {})

    def test_cwd(self):
        """Should set the child's cwd appropriately"""
        self.thread = threading.Thread(target=_run_in_background, args=(self.worker,))
        self.thread.start()
        time.sleep(0.1)
        self.worker.shutdown = True
        jid = self.queue.put(CWD, {})
        self.thread.join(1)
        self.assertFalse(self.thread.is_alive())
        expected = os.path.join(os.getcwd(), 'qless-py-workers/sandbox-0')
        self.assertEqual(self.client.jobs[jid]['cwd'], expected)

    def test_spawn_klass_string(self):
        """Should be able to import by class string"""
        worker = PatchedForkingWorker(['foo'], self.client)
        worker.klass = 'qless.workers.serial.SerialWorker'
        self.assertIsInstance(worker.spawn(), Worker)

    def test_spawn(self):
        """It gives us back a worker instance"""
        self.assertIsInstance(self.worker.spawn(), Worker)
