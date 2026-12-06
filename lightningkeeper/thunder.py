"""Compatibility import for :mod:`fulgurspec.thunder`."""

import sys

from fulgurspec import thunder as _impl

if __name__ == "__main__":
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
