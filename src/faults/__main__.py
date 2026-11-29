"""Entry point: `python -m faults --run-dir out/<run_id> [--n N] [--n-picture N] [--n-null N]`.

What this does: plants the faults, runs the checker on every copy, and prints the catch and false-alarm rates.
What it reads: the run folder named by --run-dir.
What it writes: faults/report.json, faults/report.md and faults/detail.json inside that run folder.
"""

import sys

from faults.run import main

if __name__ == "__main__":
    sys.exit(main())
