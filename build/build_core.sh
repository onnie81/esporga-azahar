#!/bin/bash
# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
# Builds the Azahar libretro core with the harness patches.
# usage: build_core.sh <linux|android|windows> <azahar checkout> <out dir> [extra patch ...]
# env: REF          commit, tag or branch to check out first (fetched from origin when missing)
#      BUILD_DIR    build directory (default: <checkout>-build-<platform>)
#      JOBS         parallel jobs (default: all cores)
#      ANDROID_NDK  NDK root, for android
#      KEEP_SYMBOLS keep an unstripped copy beside the core
#      EXTRA_CMAKE  more cmake arguments
# The checkout must be clean: the patches are applied to it and undone after the build.
set -u
PLATFORM=${1:-}; TREE=${2:-}; OUT=${3:-}
[ -n "$PLATFORM" ] && [ -n "$TREE" ] && [ -n "$OUT" ] || { sed -n 4,12p "$0" | sed 's/^# \{0,1\}//'; exit 2; }
shift 3
H=$(cd "$(dirname "$0")/.." && pwd); P=$H/patches
case $PLATFORM in linux|android|windows) ;; *) echo "unknown platform $PLATFORM"; exit 2;; esac
[ $PLATFORM = android ] && [ ! -d "${ANDROID_NDK:-}" ] && { echo "set ANDROID_NDK to the NDK root"; exit 2; }
TREE=$(cd "$TREE" && pwd) || exit 2
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd); LOG=$OUT/build.log; : > "$LOG"
B=${BUILD_DIR:-$TREE-build-$PLATFORM}; JOBS=${JOBS:-$(nproc)}
cd "$TREE" || exit 2
exec 9> "$(git rev-parse --absolute-git-dir)/esporga-build.lock"; flock 9
if [ -n "$(git status --porcelain)" ]; then
  echo "$TREE has changes; use a checkout of its own"; exit 2
fi
if [ -n "${REF:-}" ]; then
  git rev-parse -q --verify "$REF^{commit}" > /dev/null || git fetch -q origin "$REF" >> "$LOG" 2>&1 || git fetch -q origin "+refs/tags/$REF:refs/tags/$REF" >> "$LOG" 2>&1
  SHA=$(git rev-parse -q --verify "$REF^{commit}" 2>/dev/null || git rev-parse -q --verify FETCH_HEAD)
  [ -n "$SHA" ] || { echo "ref $REF not found"; exit 1; }
  git checkout -q -f --detach "$SHA" && git submodule sync -q --recursive && git submodule update -q --init --recursive >> "$LOG" 2>&1
fi
SHA=$(git rev-parse HEAD); DATE=$(git log -1 --format=%cI HEAD)
sed -i 's|^if(NOT EXISTS ${PROJECT_SOURCE_DIR}/.git/hooks/pre-commit)|if(IS_DIRECTORY ${PROJECT_SOURCE_DIR}/.git AND NOT EXISTS ${PROJECT_SOURCE_DIR}/.git/hooks/pre-commit)|' CMakeLists.txt

APPLIED=(); FAILED=()
apply() { # name command...
  local name=$1; shift
  if "$@" >> "$LOG" 2>&1; then APPLIED+=("$name"); else FAILED+=("$name"); fi
}
apply test_present.patch git apply "$P/test_present.patch"
if grep -q build_version src/core/savestate.cpp; then
  if git apply "$P/test_savestate.patch" >> "$LOG" 2>&1; then APPLIED+=(test_savestate.patch)
  elif python3 "$P/p_ss_revision.py" >> "$LOG" 2>&1; then APPLIED+=(p_ss_revision)
  else apply p_h_ssrev python3 "$P/p_h_ssrev.py"
  fi
else
  apply p_h_savestate_old python3 "$P/p_h_savestate_old.py"
fi
for p in p_az_frames p_az_script2 p_msaa_env p_g_touch p_g_sig p_g_ticks p_g_reload p_g_probe p_g_explore p_g_crash \
         p_g_nobar p_g_fsdelay p_h_perf; do
  apply $p python3 "$P/$p.py"
done
for p in "$@"; do
  [ -f "$p" ] || p=$P/${p%.py}.py
  apply "$(basename "$p" .py)" python3 "$p"
done
ABSENT=(); grep -q AntiAliasingMethod src/common/settings.h || ABSENT+=(msaa)

TARGET=citra_libretro; grep -q "add_library(citra_libretro SHARED" src/citra_libretro/CMakeLists.txt || TARGET=azahar_libretro
GEN=(); command -v ninja > /dev/null && GEN=(-G Ninja)
FLAGS=($(grep -v '^#' "$H/build/cmake_flags.txt"))
case $PLATFORM in
  linux)
    CONF=("${FLAGS[@]}" -DCITRA_WARNINGS_AS_ERRORS=OFF) ;;
  android)
    CONF=(-DENABLE_LIBRETRO=ON -DCMAKE_BUILD_TYPE=Release -DCITRA_WARNINGS_AS_ERRORS=OFF
          -DANDROID_PLATFORM=${ANDROID_PLATFORM:-android-21} -DANDROID_ABI=arm64-v8a -DANDROID_STL=c++_static
          -DCMAKE_TOOLCHAIN_FILE=$ANDROID_NDK/build/cmake/android.toolchain.cmake) ;;
  windows)
    TOOLS=$(mktemp -d); trap 'rm -rf "$TOOLS"' EXIT
    ln -s "$(command -v x86_64-w64-mingw32-gcc-ar-posix || command -v x86_64-w64-mingw32-gcc-ar)" "$TOOLS/x86_64-w64-mingw32.static-gcc-ar"
    export PATH=$TOOLS:$PATH
    CONF=(-DCMAKE_TOOLCHAIN_FILE=$H/build/mingw-x86_64.cmake "${FLAGS[@]}" -DCITRA_WARNINGS_AS_ERRORS=OFF -DENABLE_LTO=OFF) ;;
esac
mkdir -p "$B"
T0=$(date +%s)
(cd "$B" && cmake "$TREE" "${GEN[@]}" "${CONF[@]}" ${EXTRA_CMAKE:-} >> "$LOG" 2>&1 && cmake --build . --target $TARGET -j "$JOBS" >> "$LOG" 2>&1)
RC=$?
STATUS=built; [ $RC = 0 ] || STATUS="build failed"; [ ${#FAILED[@]} -gt 0 ] && [ $RC = 0 ] && STATUS="built, patches failed"
if [ $RC = 0 ]; then
  case $PLATFORM in
    linux)
      cp "$(find "$B" -name azahar_libretro.so | head -1)" "$OUT/azahar_libretro.so" ;;
    android)
      cp "$(find "$B" -name azahar_libretro.so | head -1)" "$OUT/azahar_libretro.so"
      [ -n "${KEEP_SYMBOLS:-}" ] && cp "$OUT/azahar_libretro.so" "$OUT/azahar_libretro.sym.so"
      "$ANDROID_NDK"/toolchains/llvm/prebuilt/*/bin/llvm-strip -s "$OUT/azahar_libretro.so" ;;
    windows)
      DLL=$(find "$B" -name azahar_libretro.dll | head -1)
      [ -n "${KEEP_SYMBOLS:-}" ] && cp "$DLL" "$OUT/azahar_libretro.full.dll"
      x86_64-w64-mingw32-strip -s -o "$OUT/azahar_libretro.dll" "$DLL" ;;
  esac
fi
python3 - "$OUT/build.json" "${REF:-HEAD}" "$PLATFORM" "$SHA" "$DATE" "$STATUS" "$(( $(date +%s) - T0 ))" \
  "${APPLIED[*]}" "${FAILED[*]}" "${ABSENT[*]}" <<'PY'
import json, sys
out, ref, platform, sha, date, status, seconds, applied, failed, absent = sys.argv[1:]
json.dump({'ref': ref, 'platform': platform, 'sha': sha, 'date': date, 'status': status, 'build_seconds': int(seconds),
           'patches_applied': applied.split(), 'patches_failed': failed.split(), 'absent': absent.split()},
          open(out, 'w'), indent=1)
PY
git checkout -q -- . && git clean -qfd
echo "$PLATFORM $SHA $STATUS${FAILED[*]:+ (failed: ${FAILED[*]})}"
[ $RC = 0 ]
