"""Compatibility import for :mod:`fulgurspec.acquire`."""

import sys

from fulgurspec import acquire as _impl

if __name__ == "__main__":
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
