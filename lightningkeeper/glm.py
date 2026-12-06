"""Compatibility import for :mod:`fulgurspec.glm`."""

import sys

from fulgurspec import glm as _impl

if __name__ == "__main__":
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
