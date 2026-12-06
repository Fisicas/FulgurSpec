"""Compatibility import for :mod:`fulgurspec.hardware_profile`."""

import sys

from fulgurspec import hardware_profile as _impl

sys.modules[__name__] = _impl
