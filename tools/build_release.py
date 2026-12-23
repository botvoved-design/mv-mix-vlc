# -*- coding: utf-8 -*-
# build_release.py — собирает папку релиза MV-Mix-1.0.2 из исходников проекта
# (файлы плагина, установщик, ffmpeg.exe, установщик VLC, документация).
# usage: python -I tools/build_release.py [--zip]
#   --zip  кроме папки — архив dist\MV-Mix-1.0.2.zip для вложения в релиз GitHub
# Список файлов — FILES; его же использует test\mk_kit_tmp.py (черновой комплект
# для проверок до сборки настоящего).
import glob, os, shutil, sys

P = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL_NAME = "MV-Mix-1.0.2"
REL = os.path.join(P, REL_NAME)
FFMPEG = r"D:\ffmpeg-dl\ffmpeg-9.1-essentials_build\bin\ffmpeg.exe"
FILES = ("mvmix.lua", "mvmix_ui.lua", "mvmix_launch.ps1", "mvmix_tag.ps1", "mvmix_remux.ps1", "mvmix_setup.ps1",
         "install.ps1", "uninstall.ps1", "install.bat", "uninstall.bat",
         "README.md", "CHANGELOG.md", "LICENSE", "THIRD-PARTY-NOTICES.md",
         os.path.join("licenses", "GPL-2.0.txt"), os.path.join("licenses", "GPL-3.0.txt"))
# Установщик VLC лежит в папке прошлого релиза (в репозиторий не входит):
# берём первый найденный
_cands = glob.glob(os.path.join(P, "MV-Mix-*", "vlc-3.0.24-win64.exe")) + [os.path.join(P, "vlc-3.0.24-win64.exe")]
VLC_SETUP = next((p for p in _cands if os.path.exists(p)), _cands[-1])

def main(zip_too=False):
    sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(REL, exist_ok=True)
    os.makedirs(os.path.join(REL, "licenses"), exist_ok=True)
    plan = [(os.path.join(P, n), n) for n in FILES]
    plan += [(FFMPEG, "ffmpeg.exe"), (VLC_SETUP, "vlc-3.0.24-win64.exe")]
    for src, name in plan:
        if not os.path.exists(src):
            print("НЕТ ФАЙЛА:", src); continue
        dst = os.path.join(REL, name)
        if os.path.exists(dst): os.remove(dst)
        shutil.copyfile(src, dst)
        assert open(src, "rb").read() == open(dst, "rb").read()
        print("%-26s %10d байт" % (name, os.path.getsize(dst)))
    print("релиз:", REL)
    if zip_too:
        os.makedirs(os.path.join(P, "dist"), exist_ok=True)
        out = shutil.make_archive(os.path.join(P, "dist", REL_NAME), "zip", root_dir=P, base_dir=REL_NAME)
        print("архив:", out, "%d байт" % os.path.getsize(out))

if __name__ == "__main__":
    main("--zip" in sys.argv[1:])
