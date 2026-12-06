"""Compatibility import for :mod:`fulgurspec.appearance`."""

import sys

from fulgurspec import appearance as _impl

sys.modules[__name__] = _impl
