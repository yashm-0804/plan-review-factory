"""Lets you run the report with `python -m report`.

What this does: calls the command line in report.cli.
What it reads: command line options only.
What it writes: nothing itself; see report.cli.
"""

import sys

from report.cli import main

sys.exit(main())
