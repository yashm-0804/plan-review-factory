# Install and run Plan Review Factory on your own computer

This guide is for anyone who wants to run the project on their own laptop, whether a teammate, a judge or anyone else. You don't need to know Python. **The main path needs no account and no API key.**

Last checked on 2 December 2026 on a Mac (Apple silicon), from a fresh copy of the repository with no keys. Windows and Linux follow the same steps but have not been tested yet.

## What you need

- A Mac, a Windows 10 or 11 PC, or a Linux computer.
- About 1 GB of free disk space. The setup itself is about 460 MB.
- An internet connection for the first setup only. After that, the demo runs offline.

## Step 1: Open a terminal

The terminal is a window where you type commands. Paste each command below, then press Enter.

- **Mac:** press Cmd + Space, type `Terminal`, then press Enter.
- **Windows:** open the Start menu, type `PowerShell`, then open **Windows PowerShell**.
- **Linux:** open your Terminal app.

## Step 2: Install uv

uv is a free tool that installs the right Python version and every library the project needs. Run one command:

- **Mac or Linux:**
  ```
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```
- **Windows (PowerShell):**
  ```
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```

Then **close the terminal window and open a new one**, so it can find uv. To check that it worked:

```
uv --version
```

It should print a version number, such as `uv 0.11.25`.

## Step 3: Get the code

The code is at **https://github.com/yashm-0804/plan-review-factory**. Choose one of these:

- **Option A, with git:**
  ```
  git clone https://github.com/yashm-0804/plan-review-factory.git
  cd plan-review-factory
  ```
  On a Mac without git, macOS offers to install it the first time. Accept, then run the command again. On Windows, install Git from https://git-scm.com, or use option B.
- **Option B, no git:** on the GitHub page, click the green **Code** button, then **Download ZIP**, and unzip the file. In the terminal, type `cd ` (with a space after it), drag the unzipped folder into the terminal window, then press Enter. The folder is called `plan-review-factory-main`.

## Step 4: Set it up (once)

```
uv sync
```

The first time, this downloads Python 3.14 and the libraries, a few hundred MB. It takes a few minutes. After that, it finishes in a second.

To check that it worked:

```
uv run prf --help
```

It should print `usage: prf ...` and a list of stages.

## Step 5: Start the demo page

```
uv run prf demo
```

Then open **http://127.0.0.1:8765** in your web browser. Only your own computer can reach this page. Keep the terminal window open while you use it.

## Step 6: Use the demo (no keys needed)

1. **Generate plans.** Leave the settings at **16 plans** and **seed 7**, then click **Generate plans**. It takes about 10 seconds. Click any picture to see it full size.
2. **Start the test.** Keep **replay only** ticked, then click **Start the test**. The three model cards (Qwen, Llama 4 Scout and Mistral Small) turn to a green tick within seconds. These are the models' saved answers, which ship with the code in `samples/cache/`, so nothing is sent over the internet.
3. **Open a card** to see each answer, marked right or wrong, with the model's own reasoning. Click the card again to close it.
4. **View report** compares the three models side by side.

**Why 16 plans and seed 7?** The saved answers belong to that exact set of plans, and the same settings always draw the same plans. Other settings draw new plans that have no saved answers. Each card then says "Not in the saved answers (replay only, no API call was made)", which is expected. Saved answers are matched to each picture's exact pixels. If a computer ever drew a plan differently, the cards would show that same message rather than a wrong answer.

**To stop the page:** go back to the terminal and press Ctrl + C.

## Step 7 (optional): ask the models live, with your own free keys

You only need this to get new answers from the models. Each service has a free plan, and none of them needs a card:

| Service | Used for | Where to get it | What goes in `.env` |
|---|---|---|---|
| Groq | Qwen 3.8 (demo) | console.groq.com, then **API Keys** | `GROQ_API_KEY` |
| Cloudflare Workers AI | Llama 4 Scout and Mistral Small (demo) | dash.cloudflare.com, then **Workers AI**. Copy the account ID and create an API token with Workers AI permission | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` |
| Google AI Studio | Gemma 4 (the full evaluation, not the demo) | aistudio.google.com, then **Get API key** | `GEMINI_API_KEY` |

1. Make your own settings file from the example:
   - Mac or Linux: `cp .env.example .env`
   - Windows: `copy .env.example .env`
2. Open it in a text editor:
   - Mac: `open -e .env`
   - Windows: `notepad .env`
3. Paste each key straight after its `=`, with no spaces and no quotes. Then save the file.
4. Restart the demo: press Ctrl + C, then run `uv run prf demo`.
5. Untick **replay only**, then click **Start the test**.

A live test of the demo set takes about 24 minutes, because Groq's free plan allows about one question a minute. The answers are saved, so next time **replay only** shows them instantly.

**Keep `.env` private.** Never email it, paste it into a chat or upload it. The project's `.gitignore` keeps it out of git.

## Step 8 (optional): run the whole factory once

```
uv run prf run --config config/default.toml --mode record --model fake/fake-1
```

This one command does every stage:

1. Draws 96 plans and their questions.
2. Checks every answer a second time from the pixels alone.
3. Runs the planted-mistakes test.
4. Scores the built-in stand-in model.
5. Writes a report.

The pixel check alone takes about 15 minutes. When it finishes, open `out/<run folder>/report/index.html` in your browser. The stand-in model (`fake/fake-1`) only proves that the whole pipeline runs without keys; its scores are not findings.

To run the automated tests (about 10 minutes):

```
uv run pytest -q
```

## Docker (optional)

If you already use Docker, see "Run in Docker" in the [README](../README.md#run-in-docker).

## If something goes wrong

| What you see | What to do |
|---|---|
| `uv: command not found`, or "uv is not recognized" | Close the terminal and open a new one. If it still fails, run Step 2 again. |
| An error ending in `Address already in use` when you start the demo | A demo page is already running, perhaps in another terminal window. Use that page, or press Ctrl + C in that window first. |
| The browser can't reach 127.0.0.1:8765 | The terminal running `uv run prf demo` was closed or stopped. Start it again (Step 5). |
| Every card says "Not in the saved answers" | Set 16 plans and seed 7, click **Generate plans** again, then **Start the test**. |
| A card says "No GROQ_API_KEY yet" or "No CLOUDFLARE_API_TOKEN yet" | **Replay only** was unticked and there are no keys. Tick it again, or add keys (Step 7). |
| `uv sync` stops partway | Check your internet connection and run it again. It picks up where it stopped. |
