"""Compatibility import for :mod:`fulgurspec.station_clock`."""

import sys

from fulgurspec import station_clock as _impl

sys.modules[__name__] = _impl
