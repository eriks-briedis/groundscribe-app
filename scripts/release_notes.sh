#!/usr/bin/env bash
# Prints the section of CHANGELOG.md for one version, without its heading.
# Fails when the section is missing or empty, so a release cannot go out
# without notes.
#
#   scripts/release_notes.sh 0.1.0
set -euo pipefail

version="${1:?usage: release_notes.sh <version>}"
changelog="$(dirname "$0")/../CHANGELOG.md"

notes="$(awk -v version="$version" '
  /^## / {
    if (found) exit
    if ($2 == version) { found = 1; next }
  }
  found { print }
' "$changelog")"

if [ -z "$(printf '%s' "$notes" | tr -d '[:space:]')" ]; then
  echo "CHANGELOG.md has no notes under \"## $version\"." >&2
  exit 1
fi

printf '%s\n' "$notes"
