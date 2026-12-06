"""Compatibility import for :mod:`fulgurspec.disk_usage`."""

import sys

from fulgurspec import disk_usage as _impl

sys.modules[__name__] = _impl
