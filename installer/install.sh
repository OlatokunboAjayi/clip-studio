#!/bin/bash
# Clip Studio installer for macOS (and Linux).
#   From the web:  curl -fsSL https://raw.githubusercontent.com/OlatokunboAjayi/clip-studio/main/installer/install.sh | bash
set -e
ZIP_URL="https://github.com/OlatokunboAjayi/clip-studio/releases/latest/download/ClipStudio.zip"
SRC="${CLIP_SRC:-}"
if [ -z "$SRC" ] || [ ! -d "$SRC/clipbot" ]; then
  echo "  Downloading the latest Clip Studio..."
  SRC="$(mktemp -d)"
  curl -fsSL "$ZIP_URL" -o "$SRC/c.zip"
  (cd "$SRC" && unzip -q c.zip)
fi
if [ "$(uname)" = "Darwin" ]; then APP="$HOME/Library/Application Support/ClipStudio/app"; else APP="$HOME/.clipstudio/app"; fi
echo ""; echo "  Clip Studio installer"; echo ""
echo "  [1/4] Getting the Python runtime (uv)..."
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
  export PATH="$HOME/.local/bin:$PATH"
fi
# An open Clip Studio would keep running the old version; close only its own processes.
if pgrep -f "$APP/.venv/bin/python" >/dev/null 2>&1; then
  echo "  Closing Clip Studio so it can be updated..."; pkill -f "$APP/.venv/bin/python" || true; sleep 2
fi
echo "  [2/4] Copying Clip Studio..."
mkdir -p "$APP"
rm -rf "$APP/clipbot" "$APP/pyproject.toml"
cp -R "$SRC/clipbot" "$SRC/pyproject.toml" "$APP/"
echo "  [3/4] Installing (about 300 MB: 2 minutes on fast internet, up to 15 on slow Wi-Fi)..."
export UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=4
if [ ! -x "$APP/.venv/bin/python" ]; then
  uv venv "$APP/.venv" --python 3.12 --quiet --clear || { echo "  Could not set up Python. Run this again."; exit 1; }
fi
for i in 1 2 3; do
  uv pip install --python "$APP/.venv/bin/python" "$APP" --quiet && break
  [ "$i" = 3 ] && { echo "  Install failed. Check your internet and run this again."; exit 1; }
  echo "  Network hiccup, retrying ($i/3)..."
done
echo "  [4/4] Downloading video tools (ffmpeg) and creating the app icon..."
"$APP/.venv/bin/python" -c "from clipbot import product; product.ensure_ffmpeg()" >/dev/null \
  || { echo "  Could not download the video tools (ffmpeg). Check your internet and run this again."; exit 1; }
"$APP/.venv/bin/python" -m clipbot doctor | grep -q READY \
  || { echo "  Clip Studio installed but a part is missing. Run this again."; exit 1; }
DESK="$HOME/Desktop"; mkdir -p "$DESK"
L="$DESK/Clip Studio.command"
printf '#!/bin/bash\n"%s/.venv/bin/python" -m clipbot\n' "$APP" > "$L"
chmod +x "$L"
xattr -d com.apple.quarantine "$L" 2>/dev/null || true
echo ""; echo "  Done! Clip Studio is opening in your browser."
echo "  Next time, double-click 'Clip Studio' on your Desktop."; echo ""
[ -n "${CLIP_NO_LAUNCH:-}" ] || "$APP/.venv/bin/python" -m clipbot
