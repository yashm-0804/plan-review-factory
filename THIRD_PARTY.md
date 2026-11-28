# Third-party material

Plain-language list of everything we use that we did not write, and what we deliberately left out.
The table below is generated: `uv run python scripts/security_licenses.py` (reads uv.lock and each installed
package's own licence metadata). Re-run it whenever uv.lock changes.

## Runtime dependencies (all of uv.lock's runtime closure)

| Package | Locked version | Licence |
|---|---|---|
| annotated-types | 0.8.0 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| charset-normalizer | 3.5.3 | MIT |
| colorama | 0.4.6 | BSD-3-Clause (Windows-only; not installed on macOS or Linux, so unchecked locally) |
| colorlog | 6.12.0 | MIT License |
| flatbuffers | 25.12.19 | Apache Software License |
| idna | 3.20 | BSD-3-Clause |
| imageio | 2.38.2 | BSD-2-Clause |
| lazy-loader | 0.6 | BSD-3-Clause |
| networkx | 3.7 | BSD-3-Clause |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| omegaconf | 2.4.0 | BSD License |
| onnxruntime | 1.32.0 | MIT License |
| opencv-python-headless | 5.1.0.95 | Apache Software License |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| pillow | 13.0.0 | MIT-CMU |
| protobuf | 7.36.2 | 3-Clause BSD License |
| pyclipper | 1.4.0 | MIT License |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pytesseract | 0.3.13 | Apache Software License |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| pyyaml | 6.0.4 | MIT License |
| rapidocr | 3.10.0 | Apache-2.0 |
| requests | 2.34.2 | Apache Software License |
| scikit-image | 0.26.0 | BSD License |
| scipy | 1.18.1 | BSD License |
| shapely | 2.2.0 | BSD-3-Clause |
| six | 1.17.0 | MIT License |
| tifffile | 2026.11.16 | BSD-3-Clause |
| tqdm | 4.70.1 | MPL-2.0 AND MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| urllib3 | 2.8.0 | MIT |

Notes on the table:

- Licences are copied from each package's metadata, so wording differs ("MIT License" and "MIT" are the same thing).
- certifi is MPL-2.0 and tqdm is MPL-2.0 AND MIT. MPL is a file-level copyleft: we use them unmodified as libraries, which it allows.
- No GPL or AGPL package is in the list.
- Pillow's licence is MIT-CMU (the old "HPND"), permissive.
- Developer-only tools (pytest, pre-commit, gitleaks, pip-audit) are not shipped with the results.
- `pytesseract` is only a wrapper. It calls a separately installed `tesseract` program (Apache-2.0) that we do not bundle or copy.

## Bundled files that are not Python packages

| Item | Where it lives | Licence | How we use it |
|---|---|---|---|
| Pillow's built-in default font (Aileron Regular) | Inside the Pillow wheel; `ImageFont.load_default(size=...)` in `src/factory/render/draw.py` | CC0 1.0. The font's own name table says "No Rights Reserved." and https://dotcolon.net/fonts/aileron lists CC0 1.0 (checked 2026-11-28) | Draws every label on the plans. Not copied into the repo. |
| RapidOCR model files (`PP-OCRv6_det_small.onnx`, `PP-OCRv6_rec_small.onnx`, `ch_ppocr_mobile_v2.0_cls_mobile.onnx`) | Inside the `rapidocr` wheel (`site-packages/rapidocr/models/`) | Apache-2.0 (PaddleOCR models, packaged by RapidOCR) | Used by the independent pixel checker to read labels. Never copied into the repo; `*.onnx` is git-ignored in case someone copies them locally. |

## NOT included in this repository (on purpose)

- **The NBC 2016 Part 4 PDF, and any text copied from it.** It is a licensed document. We cite it by clause number only, and our rule text is our own short paraphrase labelled "simplified from NBC 2016 Part 4; tests drawing reading, not compliance". `*.pdf` is git-ignored and the security check searches history for PDFs.
- **CubiCasa5K** (CC BY-NC, non-commercial). The organisers said a small sample may be used for local validation (reply of 22 Nov 2026). It is used only on a team member's machine, kept under `data/` or `third_party_local/` (both git-ignored), never committed, never sent to a model API, and not part of any result.
- **System fonts** (for example macOS fonts). We do not bundle or embed them. Plans use only Pillow's built-in font.
- **GPL code.** None is copied. Any tolerance checks are our own reimplementation.
- **API keys and `.env` files.** See SECURITY.md.
