#!/bin/sh
# Builds out/deck-wol.zip, the file users install through Decky Loader.
# Run `pnpm run package` (which builds the frontend first) rather than this directly.
set -eu

cd "$(dirname "$0")/.."
NAME="deck-wol"

if [ ! -f dist/index.js ]; then
  echo "dist/index.js is missing. Run 'pnpm run build' first." >&2
  exit 1
fi

rm -rf out
mkdir -p "out/$NAME/dist"
cp dist/index.js "out/$NAME/dist/"
cp -R py_modules main.py plugin.json package.json LICENSE README.md "out/$NAME/"
find "out/$NAME" -name "__pycache__" -type d -prune -exec rm -rf {} +

(cd out && zip -qr "$NAME.zip" "$NAME")
echo "Created out/$NAME.zip"
