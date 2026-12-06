"""Compatibility import for :mod:`fulgurspec.hardware`."""

import sys

from fulgurspec import hardware as _impl

sys.modules[__name__] = _impl
