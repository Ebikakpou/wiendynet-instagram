#!/usr/bin/env bash
# Commit and push changes to state/ (or the paths given) with retries.
# Usage: commit_state.sh "message" [paths...]
set -euo pipefail
MSG="$1"; shift || true
PATHS=("${@:-state}")
git config user.name "wiendynet-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A "${PATHS[@]}"
if git diff --cached --quiet; then echo "Nothing to commit."; exit 0; fi
git commit -m "$MSG [skip ci]"
for i in 1 2 3 4 5; do
  if git push; then exit 0; fi
  echo "Push rejected, rebasing (attempt $i)..."
  git pull --rebase
  sleep $((i * 3))
done
echo "::error::Could not push after 5 attempts"; exit 1
