#!/usr/bin/env bash
# Pre-publication security check: gitleaks history scan, secret-value search, forbidden files, PyPI names, pip-audit.
# Run from anywhere: bash scripts/security_check.sh [--allow-no-env]   (exit code 0 = PASS, anything else = FAIL)
# Without a .env the key-value search cannot run, so that is a FAIL; --allow-no-env is only for fresh-clone tests.
cd "$(dirname "$0")/.." || exit 2
allow_no_env=0; [ "$1" = "--allow-no-env" ] && allow_no_env=1
fail=0; skipped=0
step() { printf '\n== %s ==\n' "$1"; }

step "1. gitleaks over the full git history"
if command -v gitleaks >/dev/null; then
  gitleaks git --redact --no-banner . || { echo "FAIL: gitleaks found something"; fail=1; }
else echo "FAIL: gitleaks is not installed (brew install gitleaks)"; fail=1; fi

step "2. Real key values from .env, searched in files and history (values never printed)"
uv run --quiet python scripts/security_keyvalues.py; rc=$?
if [ "$rc" -eq 3 ]; then
  if [ "$allow_no_env" -eq 1 ]; then skipped=1; echo "(allowed by --allow-no-env)"
  else echo "FAIL: no .env on this machine, key-value check did not run"; fail=1; fi
elif [ "$rc" -ne 0 ]; then fail=1; fi

step "3. Forbidden files in history (PDFs, NBC, CubiCasa, .env, ONNX models, files over 5 MB)"
bad=$(git log --all --name-only --format= | sort -u | grep -Ei '\.pdf$|nbc|cubicasa|(^|/)\.env($|\.[a-z]+$)|\.onnx$' | grep -v '\.env\.example$' | grep -Ev '^(docs/|src/|tests/|scripts/|research/)[^ ]*\.(md|py|toml|sh)$')
big=$(git rev-list --objects --all | git cat-file --batch-check='%(objecttype) %(objectsize) %(rest)' | awk '$1=="blob" && $2>5000000 {print $3}')
if [ -n "$bad$big" ]; then echo "FAIL: forbidden or oversized paths in history:"; printf '%s\n%s\n' "$bad" "$big" | sed '/^$/d'; fail=1; else echo "none"; fi

step "4. Every dependency exists on PyPI under its exact name"
python3 scripts/security_pypi_check.py || fail=1

step "5. pip-audit (known vulnerabilities in the locked runtime dependencies)"
req=$(mktemp)
if uv export --frozen --no-dev --no-emit-project --format requirements-txt -o "$req" >/dev/null 2>&1; then
  uvx pip-audit -r "$req" --no-deps --disable-pip --progress-spinner off || { echo "FAIL: pip-audit reported vulnerabilities (or could not run)"; fail=1; }
else echo "FAIL: could not export uv.lock"; fail=1; fi
rm -f "$req"

printf '\n'
if [ "$fail" -eq 0 ] && [ "$skipped" -eq 1 ]; then echo "SECURITY CHECK: PASS (key-value check SKIPPED)"
elif [ "$fail" -eq 0 ]; then echo "SECURITY CHECK: PASS"; else echo "SECURITY CHECK: FAIL (see lines above)"; fi
exit "$fail"
