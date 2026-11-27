"""Command-line entry point for a source checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from goosnav_frame.cli import main

if __name__ == "__main__":
    sys.exit(main())
