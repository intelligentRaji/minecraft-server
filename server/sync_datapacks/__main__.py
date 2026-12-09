"""Module entry point for `python3 -m sync_datapacks`."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
