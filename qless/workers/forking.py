"""A worker that forks child processes"""

import contextlib
import os
import signal
import sys

from qless import logger, util

# Internal imports
from . import Worker
from .serial import SerialWorker


class ForkingWorker(Worker):
    """A worker that forks child processes"""

    def __init__(self, *args, **kwargs):
        Worker.__init__(self, *args, **kwargs)
        # Worker class to use
        self.klass = self.kwargs.pop('klass', SerialWorker)
        # How many children to launch
        self.count = self.kwargs.pop('workers', 0) or os.cpu_count()
        # A dictionary of child pids to information about them
        self.sandboxes = {}
        # Whether or not we're supposed to shutdown
        self.shutdown = False

    def stop(self, sig=signal.SIGINT):
        """Stop all the workers, and then wait for them"""
        for cpid in list(self.sandboxes.keys()):
            logger.warning(f'Stopping {cpid}...')
            os.kill(cpid, sig)

        # While we still have children running, wait for them
        for cpid in list(self.sandboxes.keys()):
            try:
                logger.info(f'Waiting for {cpid}...')
                pid, status = os.waitpid(cpid, 0)
                logger.warning(f'{pid} stopped with status {status >> 8}')
            except OSError:  # pragma: no cover
                logger.exception(f'Error waiting for {cpid}...')
            finally:
                self.sandboxes.pop(cpid, None)

    def spawn(self, **kwargs):
        """Return a new worker for a child process"""
        copy = dict(self.kwargs)
        copy.update(kwargs)
        # Apparently there's an issue with importing gevent in the parent
        # process and then using it in the child. This is meant to relieve that
        # problem by allowing `klass` to be specified as a string.
        if isinstance(self.klass, str):
            self.klass = util.import_class(self.klass)
        return self.klass(self.queues, self.client, **copy)

    def run(self):
        """Run this worker"""
        self.pid = os.getpid()
        self.signals(('TERM', 'INT', 'QUIT', 'HUP'))
        # Divide up the jobs that we have to divvy up between the workers. This
        # produces evenly-sized groups of jobs
        resume = self.divide(self.resume, self.count)
        try:
            for index in range(self.count):
                # The sandbox for the child worker
                sandbox = os.path.join(os.getcwd(), 'qless-py-workers', f'sandbox-{index}')
                cpid = self.fork(sandbox, resume=resume[index])
                logger.info(f'Spawned worker {cpid}')

            while self.sandboxes:
                pid, status = os.wait()
                logger.warning(f'Worker {pid} died with status {status >> 8} from signal {status & 0xFF}')
                sandbox = self.sandboxes.pop(pid)
                if not self.shutdown:
                    cpid = self.fork(sandbox)
                    logger.info(f'Spawned replacement worker {cpid}')
        finally:
            self.stop(signal.SIGKILL)

    def fork(self, sandbox, **kwargs):
        """Run a new worker in a child process, returning its pid"""
        cpid = os.fork()
        if not cpid:  # pragma: no cover
            # Our siblings aren't ours to stop
            self.sandboxes = {}
            # Move to the sandbox as the current working directory
            with Worker.sandbox(sandbox):
                os.chdir(sandbox)
                self.spawn(sandbox=sandbox, **kwargs).run()
                sys.exit(0)
        self.sandboxes[cpid] = sandbox
        if self.shutdown:
            # The handler may have run before it knew about this child
            os.kill(cpid, signal.SIGQUIT)
        return cpid

    def handler(self, signum, frame):  # pragma: no cover
        """Signal handler for this process"""
        for cpid in list(self.sandboxes.keys()):
            # It may have been reaped but not yet forgotten
            with contextlib.suppress(ProcessLookupError):
                os.kill(cpid, signum)
        # Children inherit this handler until they register their own, at which point they have no work to finish
        if signum == signal.SIGQUIT and os.getpid() == self.pid:
            # Let the children finish their current jobs
            self.shutdown = True
        elif signum != signal.SIGHUP:
            sys.exit(0)
