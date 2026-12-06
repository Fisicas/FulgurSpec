"""Compatibility import for :mod:`fulgurspec.storage`."""

import sys

from fulgurspec import storage as _impl

sys.modules[__name__] = _impl
