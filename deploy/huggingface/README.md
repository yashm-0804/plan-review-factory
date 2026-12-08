---
title: Plan Review Factory
emoji: 🏢
colorFrom: yellow
colorTo: gray
sdk: gradio
app_file: app.py
python_version: "3.14"
pinned: false
license: apache-2.0
short_description: Floor-plan questions that test if AI can read drawings
---

# Plan Review Factory: live demo

Innodata AI Hackathon, Track 2 (Visual Task Factory), team SPECODERS.

This Space runs the demo page of https://github.com/yashm-0804/plan-review-factory in **hosted mode**:

- **Works here, no key:** generate plans with the real generator (any seed, 4 to 24 plans); replay three models' saved answers for the default set (16 plans, seed 7) with each model's reasoning; open the full final report (held-out seed 2026, 96 questions, four models).
- **Needs your own API keys, on your own computer:** asking the models live. No keys are stored on this public server, so live calls are switched off here. Steps: `docs/INSTALL.md`, step 7, in the GitHub repository.
- **What does not work here** is listed precisely on the page, in "About this live demo".

`app.py` downloads the public GitHub repository at a fixed commit, installs its locked dependencies with uv and starts the project's own demo server, so this Space runs exactly the published code. (The Space uses the Gradio SDK only to get Hugging Face's free CPU; Gradio itself is not used.)
