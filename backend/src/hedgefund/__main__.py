"""Entry point for `python -m hedgefund`."""

import sys

from hedgefund.clock import SystemClock
from hedgefund.config import Settings
from hedgefund.pipeline.cli import main

if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:], Settings(), SystemClock()))
