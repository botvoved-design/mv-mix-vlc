# -*- coding: utf-8 -*-
# rg_projection.py — прогноз: что дадут теги ReplayGain всем 343 клипам.
# Для каждого клипа: нужное усиление = target − LUFS; VLC с «Защитой пиков»
# ограничивает усиление величиной −20·log10(peak) (peak — из тега, берём истинный пик).
# usage: python -I rg_projection.py <results_dir> <clips_dir>
import sys, os, glob, statistics
sys.stdout.reconfigure(encoding="utf-8")
res_dir, clips_dir = sys.argv[1:3]

rows = []
for p in glob.glob(os.path.join(res_dir, "*.tsv")):
    parts = open(p, encoding="utf-8").read().rstrip("\n").split("\t")
    if len(parts) >= 7 and parts[6] == "OK":
        rows.append((parts[0], float(parts[2]), float(parts[3])))
n = len(rows)
files = [f for f in os.listdir(clips_dir) if f.lower().endswith(".mp4")]
measured = {r[0] for r in rows}
print(f"клипов в папке: {len(files)}, измерено: {n}, без замера: {len([f for f in files if f not in measured])}")
for f in files:
    if f not in measured:
        print("   без замера:", f)

L = [r[1] for r in rows]; TP = [r[2] for r in rows]
med = statistics.median(L)
def spread(xs): return max(xs) - min(xs)
def within(xs, t, d): return sum(1 for x in xs if abs(x - t) <= d)

print(f"\nСЕЙЧАС (одно усиление на всех): разброс {spread(L):.1f} дБ, "
      f"стандартное отклонение {statistics.pstdev(L):.2f} дБ")

print("\nС ТЕГАМИ — каждый клип получает свою поправку; усиление ограничено пиком клипа")
print("(столбец «упёрлись в пик» — тихие, но динамичные клипы, которые нельзя поднять целиком)")
for target in (-14.0, -16.0, -18.0):
    for margin, mname in ((0.0, "потолок пика 0 dBTP"), (-1.0, "потолок пика −1 dBTP")):
        out = []
        capped = 0
        for l, tp in zip(L, TP):
            need = target - l
            allow = -tp + margin          # максимум усиления по пику
            eff = min(need, allow)
            if eff < need - 0.05:
                capped += 1
            out.append(l + eff)
        print(f"цель {target:.0f} LUFS, {mname}: разброс {spread(out):5.1f} дБ | "
              f"±1 дБ от цели: {within(out, target, 1):3d} ({within(out, target, 1)/n*100:4.1f}%) | "
              f"±2 дБ: {within(out, target, 2):3d} | ±3 дБ: {within(out, target, 3):3d} | "
              f"упёрлись в пик: {capped:3d} | медиана {statistics.median(out):6.2f}")

# детали для одной цели
target, margin = -18.0, -1.0
out, capped_list = [], []
for name, l, tp in rows:
    need = target - l
    allow = -tp + margin
    eff = min(need, allow)
    out.append(l + eff)
    if eff < need - 0.05:
        capped_list.append((l + eff - target, name, l, tp))
capped_list.sort()
print(f"\nцель −18 LUFS, потолок −1 dBTP: отклонение самых «неисправимых» клипов")
for dev, name, l, tp in capped_list[:12]:
    print(f"   {dev:+6.2f} дБ  (LUFS {l:6.2f}, пик {tp:5.2f})  {name}")
print(f"макс. |отклонение| среди остальных: "
      f"{max(abs(o - target) for o in out) if not capped_list else max([abs(o - target) for o in out]):.2f} дБ")
