# -*- coding: utf-8 -*-
# probe_loop.py — что происходит, если во время прохода включить в VLC «Повтор».
# Изолированный профиль; 2 размеченных клипа по 7 с (проход ~14 с).
#   python -I probe_loop.py loop   — через 4 с после старта вызвать
#                                    vlc.playlist.loop("on") (как кнопка «Повтор»)
#   python -I probe_loop.py off    — контроль: «Повтор» не трогаем
# Смотрим 55 с по наблюдающему скрипту: менялся ли первый элемент плейлиста
# (пересборка) и что писал движок.
import os, shutil, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import vlciso
vlciso.suppress_error_ui()

MODE = sys.argv[1] if len(sys.argv) > 1 else "loop"
E = os.path.join(T, "loop_probe")
CLIPS = os.path.join(E, "Клипы")
shutil.rmtree(E, ignore_errors=True); os.makedirs(CLIPS)
for n in ("E1.mp4", "E2.mp4"):
    shutil.copyfile(os.path.join(T, "e2e_tag", "Папка клипов", n), os.path.join(CLIPS, n))
iso = vlciso.make_profile(E, "loop")
iso["put_cfg"](["folder=" + CLIPS, "window=10", "poll=2", "recursive=no", "folder_sync=no",
                "hide_track_title=yes", "fixed_video_window=yes", "restart_on_stop=yes",
                "takeover=always", "target_lufs=-16", ""])
OBS = os.path.join(E, "obs.tsv")
LOG = os.path.join(E, "vlc.log")
vlciso.write_observer(iso["intf"], OBS)
intfs = "luaintf{intf=%s}:luaintf{intf=mvmix_obs}" % vlciso.ENGINE_INTF
if MODE == "loop":
    mark = os.path.join(E, "loop_on.txt").replace("/", "\\")
    open(os.path.join(iso["intf"], "mvmix_loopon.lua"), "w", encoding="utf-8").write(
        'vlc.misc.mwait(vlc.misc.mdate() + 4000000)\n'
        'local f = io.open([[%s]], "w"); f:write("on"); f:close()\n'
        'vlc.playlist.loop("on")\n' % mark)
    intfs += ":luaintf{intf=mvmix_loopon}"
vlc = vlciso.launch(["-I", "dummy", "--extraintf", intfs, "--no-video", "--aout=dummy",
                     "--file-logging", "--logmode", "text", "--logfile", LOG, "--verbose", "1"], iso["env"])
t0 = time.time()
time.sleep(55)
alive = vlc.poll() is None
if alive:
    vlc.kill(); vlc.wait(timeout=10)
time.sleep(1.0)
vlciso.stop_workers(iso["env"], iso["prof"])

rows = []
for ln in open(OBS, encoding="utf-8", errors="replace"):
    r = ln.rstrip("\n").split("\t")
    if len(r) >= 6:
        rows.append(r)
print("== режим: %s%s" % ("«Повтор» включён через 4 с после старта" if MODE == "loop" else "контроль, «Повтор» выключен",
                          "" if alive else "  (VLC завершился раньше!)"))
prev = None
starts = []
for r in rows:
    key = (r[1], r[4], r[2].rsplit("/", 1)[-1])
    if r[1] == "playing":
        cur = r[2].rsplit("/", 1)[-1]
        if not starts or starts[-1][1] != cur:
            starts.append((float(r[0]), cur))
    if key != prev:
        print("   t=%6.1f с  %-8s первый элемент id=%-4s всего=%-3s  %s" % ((float(r[0]) - float(rows[0][0])) / 1000.0, r[1], r[4], r[5], r[2].rsplit("/", 1)[-1]))
        prev = key
print("   смена клипа (с от старта наблюдения, клип): " + ", ".join("%.1f с %s" % ((t - float(rows[0][0])) / 1000.0, c) for t, c in starts))
ids = sorted({r[4] for r in rows if r[1] == "playing"})
print("   разные id первого элемента за время наблюдения: %d (%s)" % (len(ids), ", ".join(ids)))
rebuilds = 0
try:
    rebuilds = sum(1 for ln in open(LOG, encoding="utf-8", errors="replace") if "[mvmix]" in ln and ("проход завершён" in ln or "старт VLC" in ln))
except OSError:
    pass
print("   сборки плейлиста по журналу движка (старт + конец прохода): %d" % rebuilds)
