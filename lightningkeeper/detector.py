"""Compatibility import for :mod:`fulgurspec.detector`."""

import sys

from fulgurspec import detector as _impl

sys.modules[__name__] = _impl
