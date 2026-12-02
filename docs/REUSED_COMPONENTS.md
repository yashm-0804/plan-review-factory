# Reused components

Everything in this project that we did not write. Written 2026-12-01. Versions are the locked versions in `uv.lock`; licences were read on 2026-12-01 from each installed package's own metadata (`importlib.metadata` in the project's `.venv`, read-only). Where the metadata gives only a trove class such as "BSD License" the table says so. `THIRD_PARTY.md` has an older generated table that predates `google-genai`, `jinja2`, `matplotlib` and their dependencies; this file is the fuller one, and `uv run python scripts/security_licenses.py` regenerates the other.

## Python packages (all 65 in `uv.lock` apart from the project itself)

"Direct" means named in `pyproject.toml`; "dependency" means pulled in by another package. `pytest` is a development tool and is not part of the run.

| Package | Locked version | Kind | Licence |
|---|---|---|---|
| annotated-types | 0.8.0 | dependency | MIT |
| anyio | 4.16.0 | dependency | MIT |
| certifi | 2026.11.20 | dependency | MPL-2.0 |
| cffi | 2.1.1 | dependency | MIT-0 |
| charset-normalizer | 3.5.3 | dependency | MIT |
| colorama | 0.4.6 | dependency | BSD-3-Clause (Windows only; not installed here, licence not read from metadata) |
| colorlog | 6.12.0 | dependency | MIT |
| contourpy | 1.4.0 | dependency | BSD-3-Clause |
| cryptography | 50.0.2 | dependency | Apache-2.0 OR BSD-3-Clause |
| cycler | 0.12.1 | dependency | BSD |
| distro | 1.9.0 | dependency | Apache-2.0 |
| flatbuffers | 25.12.19 | dependency | Apache-2.0 |
| fonttools | 4.69.1 | dependency | MIT |
| google-auth | 2.63.1 | dependency | Apache-2.0 |
| google-genai | 3.6.1 | direct | Apache-2.0 |
| h11 | 0.16.0 | dependency | MIT |
| httpcore2 | 2.16.2 | dependency | BSD-3-Clause |
| httpx2 | 2.16.2 | dependency | BSD-3-Clause |
| httpx2-jsfetch | 1.0 | dependency | not installed here (browser-only); licence not read |
| idna | 3.20 | dependency | BSD-3-Clause |
| imageio | 2.38.2 | dependency | BSD-2-Clause |
| iniconfig | 2.3.1 | dependency | MIT |
| jinja2 | 3.1.6 | direct | BSD-3-Clause (metadata says "BSD License") |
| kiwisolver | 1.5.1 | dependency | BSD (metadata: "BSD License") |
| lazy-loader | 0.6 | dependency | BSD-3-Clause |
| markupsafe | 3.0.4 | dependency | BSD-3-Clause |
| matplotlib | 3.11.2 | direct | Matplotlib licence (PSF-based, per metadata "Python Software Foundation License") |
| networkx | 3.7 | direct | BSD-3-Clause |
| numpy | 2.5.5 | direct | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| omegaconf | 2.4.0 | dependency | BSD (metadata: "BSD License") |
| onnxruntime | 1.32.0 | direct | MIT |
| opencv-python-headless | 5.1.0.95 | dependency | Apache-2.0 |
| packaging | 26.3 | dependency | Apache-2.0 OR BSD-2-Clause |
| pillow | 13.0.0 | direct | MIT-CMU |
| pluggy | 1.7.0 | dependency | MIT |
| protobuf | 7.36.2 | dependency | BSD-3-Clause |
| pyasn1 | 0.6.5 | dependency | BSD-2-Clause |
| pyasn1-modules | 0.4.2 | dependency | BSD |
| pyclipper | 1.4.0 | dependency | MIT |
| pycparser | 3.12 | dependency | BSD-3-Clause |
| pydantic | 2.14.4 | direct | MIT |
| pydantic-core | 2.50.5 | dependency | MIT |
| pygments | 2.21.0 | dependency | BSD-2-Clause |
| pyparsing | 3.3.3 | dependency | MIT |
| pytesseract | 0.3.13 | direct | Apache-2.0 |
| pytest | 9.2.0 | direct (dev only) | MIT |
| python-dateutil | 4.0.0 | dependency | BSD-3-Clause |
| python-dotenv | 1.2.4 | direct | BSD-3-Clause |
| pyyaml | 6.0.4 | dependency | MIT |
| rapidocr | 3.10.0 | direct | Apache-2.0 |
| requests | 2.34.2 | dependency | Apache-2.0 |
| scikit-image | 0.26.0 | direct | BSD-3-Clause (metadata: "BSD License") |
| scipy | 1.18.1 | direct | BSD-3-Clause (metadata: "BSD License") |
| shapely | 2.2.0 | dependency | BSD-3-Clause |
| six | 1.17.0 | dependency | MIT |
| sniffio | 1.3.1 | dependency | MIT OR Apache-2.0 |
| tenacity | 9.1.4 | dependency | Apache-2.0 |
| tifffile | 2026.11.16 | dependency | BSD-3-Clause |
| tqdm | 4.70.1 | dependency | MPL-2.0 AND MIT |
| truststore | 0.10.5 | dependency | MIT |
| typing-extensions | 4.16.0 | dependency | PSF-2.0 |
| typing-inspection | 0.4.5 | dependency | MIT |
| tzdata | 2026.6 | dependency | Apache-2.0 |
| urllib3 | 2.8.0 | dependency | MIT |
| websockets | 17.4 | dependency | BSD-3-Clause |
Notes:
- No GPL or AGPL package is in the list. Two packages are MPL-2.0 (`certifi`, `tqdm`), a file-level licence; we use them unmodified as libraries.
- `shapely` is in the lock file (pulled in by another package); our own code does not use it (`research/notes/teammate-archfactory-review-2026-11-29.md`, row 3).
- `pytesseract` is a wrapper for a separately installed `tesseract` program, a fallback for the text reader. We do not bundle that program.
- `colorama` and `httpx2-jsfetch` are not installed on macOS or Linux here, so their licences were not read from metadata.
- What each direct package does: Pillow draws the sheets and the scanned look; NumPy, SciPy, scikit-image and OpenCV do the checker's image work (walls, gaps, flood fills, path finding); networkx holds the door graph; RapidOCR with onnxruntime reads printed labels; pydantic checks settings; python-dotenv reads `.env`; Jinja2 builds report and human-sheet pages; matplotlib draws report charts; `google-genai` is Google's official SDK for the Gemini adapter.
- The Groq, Cloudflare and Ollama adapters use only the Python standard library (`urllib`), so they add no packages.

## Fonts

No font file is bundled. Labels use Pillow's built-in default font (Aileron Regular), which ships inside the Pillow wheel and is CC0 1.0 (the font's own name table says "No Rights Reserved"; https://dotcolon.net/fonts/aileron lists CC0, checked 2026-11-28, `THIRD_PARTY.md`). DejaVu Sans was planned in the build plan but not used (`STUDIO.md`, decision 2026-11-23). System fonts are never embedded.

## Model files in the packages

RapidOCR's three ONNX model files (`PP-OCRv6_det_small.onnx`, `PP-OCRv6_rec_small.onnx`, `ch_ppocr_mobile_v2.0_cls_mobile.onnx`) come inside the `rapidocr` wheel (PaddleOCR models, Apache-2.0 per `THIRD_PARTY.md`). We never copy them into the repository (`*.onnx` is git-ignored). The Docker image gets them by installing the wheel.

## Models we call, and their providers' terms

| Model | Maker | Provider and plan | Terms |
|---|---|---|---|
| Gemma 4 26B (`gemma-4-26b-a4b-it`) | Google | Gemini API, free tier | Google's free tier may use prompts to improve its products (`research/notes/free-vision-models-2026-11-30.md`); we send only synthetic images and questions. Model licence not reviewed |
| Qwen 3.8 27B (`qwen/qwen3.8-27b`) | Alibaba | Groq, free plan, preview model | Groq's terms on benchmarking not found; model licence not reviewed |
| Llama 4 Scout 17B (`@cf/meta/llama-4-scout-17b-16e-instruct`) | Meta | Cloudflare Workers AI, free plan (10,000 neurons a day) | Cloudflare terms on benchmarking not found; the Llama licence is accepted by Cloudflare for hosted use, not reviewed by us |
| Mistral Small 3.1 24B (`@cf/mistralai/mistral-small-3.1-24b-instruct`) | Mistral | Cloudflare Workers AI, free plan | as above |

We do not download or redistribute any of these models' weights. Also configured, not used in the final run: Gemma 4 31B and Gemini 3.6 Flash (Gemini API free tier), Gemma 4 e4b (run locally in Ollama, free). Llama 3.2 Vision was tried locally, did not load, and was deleted. Limits and model names were checked on 2026-11-29 and 2026-11-30 (`config/models.toml` comments). The summary of provider terms we could not find is in `research/notes/free-vision-models-2026-11-30.md`; reading each provider's current terms before reuse is the reader's job.

## Datasets considered and not used

| Dataset | What it is | Licence | Why not used |
|---|---|---|---|
| CubiCasa5K | 5,000 real floor plans with SVG annotations | CC BY-NC 4.0 (checked 2026-11-22) | The organisers allowed a small local sample for validation (reply of 2026-11-22), but the planned real-plan check was not run. No file from it is in the repository, any result or any model call |
| Structured3D | 3D indoor scenes | not checked | The teammate's review calls it a second-phase option; no time for a 3D family (`research/notes/teammate-dataset-review-2026-11-29.md`) |
| CLEVR, VQA v2, ChartQA | question-answering benchmarks on rendered scenes, everyday photos and charts | not checked | Not floor plans. Used for ideas only: CLEVR's generate-then-question method, VQA v2's complementary pairs (our minimal pairs) |
| ArchSIBench, DrawingVQA, FloorplanQA, AECV-Bench, ARCH-B | architecture benchmarks | ArchSIBench data is CC BY-NC-ND 4.0 per arXiv; others not checked | Cited as prior art only; none of their data is used |

## Other material kept out on purpose

- The NBC 2016 Part 4 document and any text copied from it. We cite clause numbers and write our own short paraphrase. PDFs are git-ignored and the security check searches the history for them.
- API keys and `.env` files (`SECURITY.md`).
- Starter repositories and the Harbor task format: Track 1 only (`research/notes/organiser-resources-2026-11-29.md`).

## Tools

Claude Code (Anthropic) wrote the code; see the declaration in `docs/TECHNICAL_EXPLANATION.md`. Development tools that are not shipped: uv (package manager), pre-commit and gitleaks (secret scan before each commit), pip-audit, Docker with Colima for the container test.
