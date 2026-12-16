#!/bin/bash
# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
# The golden pipeline end to end on a public-domain homebrew: the particles example of devkitPro's 3ds-examples,
# built with START not quitting, since the boot input presses it. Needs devkitPro with the 3DS examples.
# usage: homebrew.sh <runner> <core> <work dir>   env: DEVKITPRO, FRAMES (default 1800)
set -e
RUNNER=$1; CORE=$2; W=$3
[ -n "$W" ] || { sed -n 4,6p "$0" | sed 's/^# //'; exit 2; }
H=$(cd "$(dirname "$0")/.." && pwd)
SRC=${DEVKITPRO:-/opt/devkitpro}/examples/3ds/graphics/gpu/particles
[ -d "$SRC" ] || { echo "no $SRC: set DEVKITPRO"; exit 2; }
export DEVKITPRO=${DEVKITPRO:-/opt/devkitpro}
export DEVKITARM=${DEVKITARM:-$DEVKITPRO/devkitARM}
export PATH=$DEVKITPRO/tools/bin:$DEVKITARM/bin:$PATH
rm -rf "$W"; mkdir -p "$W/roms"
cp -r "$SRC" "$W/particles"
sed -i '/if (kDown & KEY_START)/{N;d}' "$W/particles/source/main.c"
make -s -C "$W/particles" > "$W/make.log" 2>&1
cp "$W/particles/particles.3dsx" "$W/roms/"
python3 "$H/goldens/game.py" --runner "$RUNNER" --core "$CORE" --roms "$W/roms" --goldens "$W/goldens" \
  --frames "${FRAMES:-1800}" particles.3dsx
grep -q '^ok' "$W/goldens/particles/status.txt"
