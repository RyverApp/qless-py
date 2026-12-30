"""A base class for all of our common tests"""

import atexit
import logging
import os
import unittest

import redis
from testcontainers.community.redis import RedisContainer

# Qless stuff
import qless

if any(os.environ.get(name) for name in ('REDIS_HOST', 'REDIS_PORT', 'REDIS_DB')):
    REDIS_HOST = os.environ.get('REDIS_HOST') or 'localhost'
    REDIS_PORT = int(os.environ.get('REDIS_PORT') or 6379)
    REDIS_DB = int(os.environ.get('REDIS_DB') or 0)
else:
    _CONTAINER = RedisContainer(f'redis:{os.environ.get("REDIS_VERSION") or "7-alpine"}')
    _CONTAINER.start()
    atexit.register(_CONTAINER.stop)
    REDIS_HOST = _CONTAINER.get_container_host_ip()
    REDIS_PORT = int(_CONTAINER.get_exposed_port(_CONTAINER.port))
    REDIS_DB = 0

REDIS_URL = f'redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}'


class TestQless(unittest.TestCase):
    """Base class for all of our tests"""

    @classmethod
    def setUpClass(cls):
        qless.logger.setLevel(logging.CRITICAL)
        cls.redis = redis.Redis.from_url(REDIS_URL)
        # Clear the script cache, and nuke everything
        cls.redis.execute_command('script', 'flush')

    def setUp(self):
        assert len(self.redis.keys('*')) == 0
        # The qless client we're using
        self.client = qless.Client(REDIS_URL)
        self.worker = qless.Client(REDIS_URL)
        self.worker.worker_name = 'worker'

    def tearDown(self):
        # Ensure that we leave no keys behind, and that we've unfrozen time
        self.redis.flushdb()
