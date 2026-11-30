import sys

from human.cli import sample_main, score_main

if __name__ == "__main__":
    cmd, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    sys.exit(sample_main(rest) if cmd == "sample" else score_main(rest) if cmd == "score" else print("usage: python -m human sample|score ...") or 2)
