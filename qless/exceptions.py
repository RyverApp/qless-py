"""Some exception classes"""

import re


class QlessException(Exception):
    """Any and all qless exceptions"""

    @staticmethod
    def from_error(message):
        """Build the most specific exception for an error raised by qless-core"""
        # Each command words these differently, e.g. "handed out to", "given to" or "running with"
        if re.search(r'Job .* (to|with) another worker: ', message):
            return LostLockException(message)
        if re.search(r'Job (.* )?does not exist|No recurring job ', message):
            return InvalidJobException(message)
        return QlessException(message)


class LostLockException(QlessException):
    """Lost lock on a job"""


class InvalidJobException(QlessException):
    """The job does not exist"""
