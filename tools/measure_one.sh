#!/bin/bash
# measure_one.sh <ffmpeg-bin> <results-dir> <file>
# (xargs подставляет путь файла последним аргументом)
# Формат строки: имя\tдлительность_с\tLUFS_i\tdBTP_tp\tLRA\tthresh\t(OK|ERROR: причина)
set -u
BIN="$1"; RES="$2"; f="$3"
name=$(basename "$f")
outf="$RES/$name.tsv"

# нативные exe не понимают MSYS-пути с апострофами/скобками —
# конвертируем в Windows-путь (D:/...) сами, минуя эвристику MSYS2
w=$(cygpath -m "$f")

dur=$("$BIN/ffprobe.exe" -v error -show_entries format=duration -of csv=p=0 "$w" 2>/dev/null | tr -d '\r')

out=$("$BIN/ffmpeg.exe" -hide_banner -nostats -i "$w" -vn -sn -dn -map 0:a:0 -af loudnorm=print_format=json -f null - 2>&1)
i_i=$(grep -oE '"input_i" *: *"[^"]*"' <<<"$out" | sed 's/.*: *"//; s/"//' | tr -d '\r')
i_tp=$(grep -oE '"input_tp" *: *"[^"]*"' <<<"$out" | sed 's/.*: *"//; s/"//' | tr -d '\r')
i_lra=$(grep -oE '"input_lra" *: *"[^"]*"' <<<"$out" | sed 's/.*: *"//; s/"//' | tr -d '\r')
i_thr=$(grep -oE '"input_thresh" *: *"[^"]*"' <<<"$out" | sed 's/.*: *"//; s/"//' | tr -d '\r')

if [ -n "$i_i" ] && [ "$i_i" != "-inf" ]; then
    printf '%s\t%s\t%s\t%s\t%s\t%s\tOK\n' "$name" "$dur" "$i_i" "$i_tp" "$i_lra" "$i_thr" > "$outf"
else
    reason=$(grep -oE 'does not contain any audio stream|Invalid data found|No audio streams' <<<"$out" | head -1)
    printf '%s\t%s\t\t\t\t\tERROR: %s\n' "$name" "$dur" "${reason:-ffmpeg failed}" > "$outf"
fi
