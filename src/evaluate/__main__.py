"""Lets you type `python -m evaluate ...` to run the evaluation.

What this does: calls the command-line entry point in cli.py.
What it reads: the command-line arguments.
What it writes: nothing itself; see cli.py.
"""

import sys

from evaluate.cli import main

sys.exit(main())
