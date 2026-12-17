#!/usr/bin/env bash
# Fails if any VITE_ variable name looks like a secret (API.md §12, AGENTS.md §8.1).
# \b keeps names that merely contain "VITE_" (such as INVITE_TOKEN_TTL_HOURS) out.
# VITE_ variables are compiled into the browser bundle and are public by definition.
set -euo pipefail
cd "$(dirname "$0")/../.."
matches=$(grep -rhoE '\bVITE_[A-Z0-9_]+' frontend --include='*.ts' --include='*.vue' --include='*.json' \
  --include='.env*' --exclude-dir=node_modules --exclude-dir=dist .env.example 2>/dev/null \
  | sort -u | grep -E 'KEY|SECRET|TOKEN|PASSWORD' || true)
if [[ -n "$matches" ]]; then
  echo "Secret-like VITE_ variables found (these would ship to the browser):"
  echo "$matches"
  exit 1
fi
echo "OK: no secret-like VITE_ variables."
