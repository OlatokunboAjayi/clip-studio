#!/bin/bash
# Double-click to install Clip Studio (first time: right-click > Open).
cd "$(dirname "$0")"
CLIP_SRC="$(pwd)" bash installer/install.sh
