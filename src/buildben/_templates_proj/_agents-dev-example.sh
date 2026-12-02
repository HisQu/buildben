#!/usr/bin/env bash
# Check development prerequisites from the repository root.
set -eu

for file in pyproject.toml justfile docs/Development.md; do
    if [[ ! -r "$file" ]]; then
        printf 'Missing or unreadable %s. Run from the repository root.\n' "$file" >&2
        exit 1
    fi
done

printf 'Development files are present.\n'
