# -*- coding: utf-8 -*-
# mk_kit_tmp.py — черновой комплект из исходников в test\kit_tmp\MV-Mix-1.0.2
# (для проверок установщика и сценария запуска ДО сборки настоящего
# комплекта: тот собирает tools/build_release.py — уже по слову пользователя).
# Файлы — те же (список build_release.FILES); ffmpeg.exe и установщик VLC
# берутся жёсткими ссылками из готовой папки комплекта.
# Затем: set MV_TEST_KIT=<папка> и запускать install_check.py / launch_check.py
# usage: python -I mk_kit_tmp.py
import os, shutil, sys
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(T), "tools"))
import build_release as br
sys.stdout.reconfigure(encoding="utf-8")
SRC_KIT = os.path.join(br.P, br.REL_NAME)
DST = os.path.join(T, "kit_tmp", br.REL_NAME)
shutil.rmtree(os.path.join(T, "kit_tmp"), ignore_errors=True)
os.makedirs(os.path.join(DST, "licenses"))
n = 0
for name in br.FILES + ("ffmpeg.exe", "vlc-3.0.24-win64.exe",):
    src = os.path.join(br.P, name)
    if name in ("ffmpeg.exe", "vlc-3.0.24-win64.exe"):
        src = os.path.join(SRC_KIT, name)
    if not os.path.exists(src):
        print("нет (пропущено):", name); continue
    dst = os.path.join(DST, name)
    if os.path.exists(dst): os.remove(dst)
    try:
        os.link(src, dst)          # жёсткая ссылка: и большие файлы не копируем
    except OSError:
        shutil.copyfile(src, dst)
    n += 1
print("черновой комплект:", DST, "— файлов:", n)
print("запуск проверок:   set MV_TEST_KIT=%s" % DST)
