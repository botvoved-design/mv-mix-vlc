# -*- coding: utf-8 -*-
# replaygain_analysis.py — подбор VLC audio-replay-gain-default (плоский gain, дБ)
# по измеренным LUFS/dBTP (tools/loudness_results/*.tsv).
# usage: python -I replaygain_analysis.py <results_dir> <clips_dir> <ffprobe.exe>
import sys, os, glob, json, statistics, subprocess
import concurrent.futures as cf

# консоль Git Bash ждёт UTF-8, а python -I печатает в ANSI-кодировке
sys.stdout.reconfigure(encoding="utf-8")

res_dir, clips_dir, ffprobe = sys.argv[1:4]

# ---------- измерения ----------
rows = []
for p in glob.glob(os.path.join(res_dir, "*.tsv")):
    with open(p, encoding="utf-8") as fh:
        parts = fh.read().rstrip("\n").split("\t")
    if len(parts) >= 7 and parts[6] == "OK":
        rows.append((parts[0], float(parts[2]), float(parts[3]), float(parts[4])))
rows.sort(key=lambda r: r[0].lower())
n = len(rows)
L = [r[1] for r in rows]      # LUFS
TP = [r[2] for r in rows]     # dBTP
names = [r[0] for r in rows]

def pctl(xs, p):
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    f, c = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)

print(f"клипов: {n}")

# ---------- теги ReplayGain ----------
def tags(path):
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format_tags",
                        "-of", "json", path], capture_output=True)
    try:
        return json.loads(r.stdout.decode("utf-8", "replace")).get("format", {}).get("tags") or {}
    except Exception:
        return {}

files = sorted(f for f in os.listdir(clips_dir) if f.lower().endswith(".mp4"))
with cf.ThreadPoolExecutor(8) as ex:
    allt = list(ex.map(lambda f: (f, tags(os.path.join(clips_dir, f))), files))
with_rg = [f for f, t in allt if any("replay" in k.lower() for k in t)]
any_tags = sum(1 for _, t in allt if t)
print(f"файлов с какими-либо метаданными-тегами: {any_tags}; с тегами ReplayGain: {len(with_rg)}")
for f in with_rg[:10]:
    print("   RG:", f)

# ---------- истинные пики ----------
print("\nИстинный пик (dBTP), перцентили:")
for p in (0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.99, 1.0):
    print(f"   p{int(p*100):<3d} {pctl(TP, p):7.2f}")

medL = statistics.median(L)
print(f"\nГромкость: медиана {medL:.2f} LUFS, среднее {statistics.fmean(L):.2f}, "
      f"мин {min(L):.2f}, макс {max(L):.2f}, разброс {max(L)-min(L):.2f} дБ")

# ---------- таблица решений ----------
# G — значение параметра (дБ). Клип «звонит» (выше полного масштаба), если TP+G > 0;
# выше рекомендованного потолка EBU R128 (-1 dBTP), если TP+G > -1.
print("\nG(дБ) | клипов >0 dBTP | >-1 dBTP | медиана | самый громкий | самый тихий")
for G in (0, -1, -2, -3, -3.25, -4, -4.5, -5, -5.5, -6, -6.5, -7, -8):
    over0 = sum(1 for t in TP if t + G > 0)
    over1 = sum(1 for t in TP if t + G > -1)
    print(f"{G:6.2f} | {over0:3d} ({over0/n*100:4.1f}%) | {over1:3d} ({over1/n*100:4.1f}%) | "
          f"{medL+G:7.2f} | {max(L)+G:7.2f} | {min(L)+G:7.2f}")

# ---------- критерии ----------
max_i = TP.index(max(TP))
g_all = -1 - max(TP)
print(f"\n[1] Ни один клип не выше -1 dBTP:  G = {g_all:.2f} дБ  (ограничивает: {names[max_i]}, TP {max(TP):.2f})")
for p in (0.90, 0.95, 0.99):
    print(f"[2] {int(p*100)}% клипов не выше -1 dBTP: G = {-1 - pctl(TP, p):.2f} дБ")
for target in (-12, -14, -16, -18, -23):
    print(f"[3] медиана на {target} LUFS: G = {target - medL:.2f} дБ")

# какой процент клипов при G=g_all остаётся в пределах +-1 дБ вокруг новой медианы
for G in (g_all, -7.0):
    dev = [l - medL for l in L]
    inside = sum(1 for d in dev if abs(d) <= 1)
    print(f"при G={G:.2f}: разброс между клипами всё ещё {max(L)-min(L):.1f} дБ; "
          f"в пределах +-1 дБ от медианы {inside} клипов ({inside/n*100:.0f}%)")

# топ ограничителей
order = sorted(range(n), key=lambda i: -TP[i])
print("\n10 клипов с самым высоким истинным пиком:")
for i in order[:10]:
    print(f"   TP {TP[i]:6.2f}  LUFS {L[i]:7.2f}  {names[i]}")
