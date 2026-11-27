#!/bin/sh
set -eu

out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
pnpm run build:app --outDir "$out"
diff -qr ../src/teletty/static "$out"
