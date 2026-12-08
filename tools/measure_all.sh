#!/bin/bash
# measure_all.sh — снимает громкость всех mp4 из папки (4 параллельных потока),
# с продолжаемостью: уже измерённые файлы пропускаются.
# measure_all.sh <ffmpeg-bin> <clips-dir> <results-dir>
set -u
BIN="$1"; SRC="$2"; RES="$3"
TOOLS="D:/Coding/PlayListVLS/tools"
mkdir -p "$RES"
find "$SRC" -maxdepth 1 -type f -iname '*.mp4' -print0 |
    xargs -0 -P 4 -n 1 bash "$TOOLS/measure_one.sh" "$BIN" "$RES" 2>/dev/null
echo "DONE: $(ls "$RES" | wc -l) результатов в $RES"
