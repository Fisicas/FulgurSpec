"""Compatibility import for :mod:`fulgurspec.spool`."""

import sys

from fulgurspec import spool as _impl

sys.modules[__name__] = _impl
