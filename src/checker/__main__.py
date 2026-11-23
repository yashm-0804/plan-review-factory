"""What this does: lets `python -m checker` start the checker.
What it reads: command-line arguments.
What it writes: nothing itself; see cli.py."""
import sys

from .cli import main

sys.exit(main())
