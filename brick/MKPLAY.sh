#!/bin/bash
# MKPLAY launcher for Knulli — goes in /userdata/roms/ports/
# The app itself lives in /userdata/roms/ports/mkplay/

DIR="/userdata/roms/ports/mkplay"
cd "$DIR" || exit 1

# Bundled Python libs (only if the probe says numpy/pygame are missing)
export PYTHONPATH="$DIR/libs:$PYTHONPATH"
export PYGAME_HIDE_SUPPORT_PROMPT=1

python3 mkplay.py --fullscreen > "$DIR/mkplay.log" 2>&1
