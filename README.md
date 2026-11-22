# Plan Review Factory

A task factory for the Innodata AI Hackathon, Track 2 (Visual Task Factory). It generates commercial floor plans, asks the questions a plan reviewer asks (doors, escape routes, simplified fire-safety rules from NBC 2016 Part 4), computes every answer from the building data, checks each answer a second way from the pixels alone, and measures how well multimodal AI models read the drawings.

**Status:** early setup (2026-11-22). Only the command skeleton exists; every stage says "not built yet" until it is.

## Setup

You need [uv](https://docs.astral.sh/uv/). Then, from this folder:

```
uv sync
uv run prf --help
uv run pytest
```

Model keys are optional and go in a `.env` file copied from `.env.example`. Never commit `.env`.

## For contributors

Install the secret-scanning hook once per clone, so a commit containing anything that looks like a key is blocked:

```
pre-commit install
```

## Disclosure

This project is built with AI coding assistance (Claude Code). The organisers allow this with disclosure (support reply, 2026-11-22).
