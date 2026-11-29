#!/bin/sh
# Builds out/Awaken.zip, the file users install through Decky Loader.
# Run `pnpm run package` (which builds the frontend first) rather than this directly.
set -eu

cd "$(dirname "$0")/.."
NAME="awaken"  # The plugin's folder on the Steam Deck.
# Decky takes the plugin's name from the zip's file name when installing from
# a link, and only replaces the old version if it matches plugin.json.
ZIP="$(node -p "require('./plugin.json').name").zip"

if [ ! -f dist/index.js ]; then
  echo "dist/index.js is missing. Run 'pnpm run build' first." >&2
  exit 1
fi

rm -rf out
mkdir -p "out/$NAME/dist"
cp dist/index.js "out/$NAME/dist/"
cp -R py_modules main.py plugin.json package.json LICENSE README.md THIRD_PARTY_NOTICES.md "out/$NAME/"
find "out/$NAME" -name "__pycache__" -type d -prune -exec rm -rf {} +

(cd out && zip -qr "$ZIP" "$NAME")
echo "Created out/$ZIP"
