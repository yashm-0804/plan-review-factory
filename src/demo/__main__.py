"""Lets you type `python -m demo` to start the demo page.

What this does: calls the command-line entry point in server.py.
What it reads: the command-line arguments.
What it writes: nothing itself; see server.py.
"""

import sys

from demo.server import main

sys.exit(main())
