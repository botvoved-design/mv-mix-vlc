# -*- coding: utf-8 -*-
# worker_e2e.py — сквозная проверка разметки настоящим кодом движка:
#   run_detached (VBS из mvmix.lua) -> wscript -> рабочий процесс mvmix_tag.ps1
#   -> ffmpeg -> *.err/*.done -> теги через write_rg_tags движка.
# usage: python -I worker_e2e.py
import os, shutil, subprocess, sys, time, re
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import localcfg
PROJ = os.path.dirname(T)
APPVLC = os.path.join(os.environ["APPDATA"], "vlc")
INTF = os.path.join(APPVLC, "lua", "intf")
WORK = os.path.join(APPVLC, "mvmix_work")
TOOLS = os.path.join(APPVLC, "mvmix")
VLC = r"C:\Program Files\VideoLAN\VLC\vlc.exe"
SRC = localcfg.need("clips")   # реальная папка этой машины (test\local_paths.txt)
TMP = os.path.join(T, "tagtmp")

def rd(p):
    return open(p, "rb").read().decode("utf-8", "replace") if os.path.exists(p) else None

def run_lua(body, marker, timeout=40):
    """выполнить Lua в intf-контексте VLC; тело — с дескрипторами путей как есть"""
    probe = os.path.join(INTF, "mvmix_e2e.lua")
    src = "MVMIX_TEST = true\nlocal ok, M = pcall(dofile, [[D:\\Coding\\PlayListVLS\\mvmix.lua]])\n" \
          "local L = {}\nlocal function w(s) L[#L+1] = tostring(s) end\n" \
          + body + "\n" \
          "local h = io.open([[" + marker + "]], 'wb'); h:write(tostring(ok) .. '\\n' .. table.concat(L, '\\n')); h:close()\n"
    if os.path.exists(marker):
        os.remove(marker)
    open(probe, "w", encoding="utf-8").write(src)
    p = subprocess.Popen([VLC, "-I", "dummy", "--extraintf", "luaintf{intf=mvmix_e2e}",
                          "--no-audio", "--no-video"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while not os.path.exists(marker) and time.time() - t0 < timeout:
        time.sleep(0.2)
    p.kill(); p.wait(timeout=10); os.remove(probe)
    time.sleep(0.3)
    if not os.path.exists(marker):
        return None, "нет маркера"
    lines = rd(marker).split("\n", 1)
    return lines[0] == "true", (lines[1] if len(lines) > 1 else "")

# ---------- подготовка ----------
shutil.rmtree(TMP, ignore_errors=True); os.makedirs(TMP)
shutil.rmtree(WORK, ignore_errors=True); os.makedirs(WORK)
shutil.rmtree(TOOLS, ignore_errors=True); os.makedirs(TOOLS)
shutil.copyfile(os.path.join(PROJ, "mvmix_tag.ps1"), os.path.join(TOOLS, "mvmix_tag.ps1"))
if not os.path.exists(os.path.join(TOOLS, "ffmpeg.exe")):
    shutil.copyfile(r"D:\ffmpeg-dl\ffmpeg-9.1-essentials_build\bin\ffmpeg.exe", os.path.join(TOOLS, "ffmpeg.exe"))

hard = os.path.join(TMP, "A & B - 100% [тест] 'имя' (x).mp4")       # & % [ ] ' кириллица
plain = os.path.join(TMP, "plain clip.mp4")
broken = os.path.join(TMP, "broken.mp4")
shutil.copyfile(os.path.join(SRC, localcfg.need("src_d")), hard)
shutil.copyfile(os.path.join(SRC, localcfg.need("src_e")), plain)
open(broken, "wb").write(b"this is not a video" * 100)

jobs = {"m1": hard, "m2": plain, "m3": broken}
for k, v in jobs.items():
    open(os.path.join(WORK, k + ".txt"), "wb").write(b"\xef\xbb\xbf" + v.encode("utf-8") + b"\r\n")
open(os.path.join(WORK, "progress.txt"), "wb").write(b"0\t3\t0\t")

# ---------- запуск настоящим run_detached ----------
ok, log = run_lua(
    'w("run_detached=" .. tostring(M.run_detached("mvmix_work\\\\tag.vbs", "\\\\vlc\\\\mvmix\\\\mvmix_tag.ps1", "mvmix_work")))',
    os.path.join(T, "e2e_launch.txt"))
print("Lua ok:", ok, "|", log.strip())

# ---------- ожидание результатов ----------
t0 = time.time()
while time.time() - t0 < 150:
    if all(os.path.exists(os.path.join(WORK, k + ".done")) for k in jobs):
        break
    time.sleep(0.5)
print("все done за %.1f с" % (time.time() - t0))
for k in sorted(jobs):
    d = rd(os.path.join(WORK, k + ".done"))
    err = rd(os.path.join(WORK, k + ".err")) or ""
    m = re.search(r'"input_i"\s*:\s*"([^"]+)"', err)
    tp = re.search(r'"input_tp"\s*:\s*"([^"]+)"', err)
    print(f"  {k}: done={d!r} input_i={m.group(1) if m else '-'} input_tp={tp.group(1) if tp else '-'}")

# ---------- завершение рабочего процесса, как делает движок ----------
open(os.path.join(WORK, "finished.txt"), "wb").write(b"3\t2\t1\t0")
time.sleep(2.5)
left = subprocess.run(["powershell", "-NoProfile", "-Command",
    "(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.CommandLine -like '*mvmix_tag*' } | Measure-Object).Count"],
    capture_output=True).stdout.decode("utf-8", "replace").strip()
print("рабочих процессов осталось после finished.txt:", left)
