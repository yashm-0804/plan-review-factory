# How it works, in plain words

One section per part of the factory, written for the team so that at least two of us can explain every part to a judge. Each section says what the part does, what it reads, what it writes, and why it is built that way. Sections are added as each part is built.

## The `prf` command (`src/factory/cli.py`)

**What it does.** `prf` is the single command for the whole factory. You type a stage after it, for example `prf generate` or `prf run`, and it starts that stage.

**What it reads.** Only what you type.

**What it writes.** Nothing itself. Each stage writes its own files.

**Why.** One command with named stages is easy to demo, easy for judges to run, and easy for us to explain. Stages that are not built yet print "not built yet" with the checklist item that will build them, so the tool never pretends to work.

## The secret-scanning hook (`.pre-commit-config.yaml`)

**What it does.** Before every commit, a tool called gitleaks scans the files being committed for anything that looks like a password or API key. If it finds one, the commit is blocked.

**Why.** The repository will become public at submission. A leaked key could be used by anyone to spend our credits, so the check runs automatically instead of relying on memory.
