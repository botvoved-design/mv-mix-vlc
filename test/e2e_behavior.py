# -*- coding: utf-8 -*-
# e2e_behavior.py — поведение плагина в VLC (изолированный профиль):
#   1) takeover=auto: VLC открыт с чужим файлом — плагин не вмешивается,
#      ничего не размечает; после окончания чужого файла включает автоплейлист;
#   2) ручной переход во встроенном плейлисте (gotoitem на 3-й клип) — клип
#      играет до конца, затем плейлист продолжается (конец прохода → новый проход);
#   3) смена настроек (окно пишет mvmix.cfg) — автоматическая пересборка.
# VLC: --no-video, --aout=dummy (без окна и звука).
# usage: python -I e2e_behavior.py
import os, shutil, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import vlciso
vlciso.suppress_error_ui()
E = os.path.join(T, "e2e_beh")
CLIPS = os.path.join(E, "clips")
FOREIGN_DIR = os.path.join(E, "foreign")
FOREIGN = os.path.join(FOREIGN_DIR, "Foreign Clip.mp4")
SRC = os.path.join(T, "e2e_tag", "Папка клипов")    # уже размеченные клипы e2e_tagging
results = []
def rep(ok, text, extra=None):
    results.append(ok)
    print(("  OK   " if ok else "  FAIL ") + text + ("" if extra is None else "  [%s]" % extra), flush=True)

shutil.rmtree(E, ignore_errors=True); os.makedirs(CLIPS); os.makedirs(FOREIGN_DIR)
ours = {"Loud Clip.mp4": "Loud Clip.mp4", "Quiet Clip.mp4": "Quiet Clip.mp4",
        "D & Co 100% [тест] 'имя'.mp4": "D & Co 100% [тест] 'имя'.mp4"}
for n in ours:
    shutil.copyfile(os.path.join(SRC, n), os.path.join(CLIPS, n))
shutil.copyfile(os.path.join(SRC, "E1.mp4"), FOREIGN)            # 7 с, вне нашей папки
iso = vlciso.make_profile(E, "beh")
CFG = os.path.join(iso["prof"], "mvmix.cfg")
iso["put_cfg"](["folder=" + CLIPS, "window=10", "poll=2", "recursive=no", "folder_sync=no",
                "hide_track_title=yes", "fixed_video_window=yes", "restart_on_stop=yes", "takeover=auto",
                "target_lufs=-16", ""])
OBS = os.path.join(E, "obs.tsv")
ACT = os.path.join(E, "act.txt")
vlciso.write_observer(iso["intf"], OBS)
# исполнитель команд теста: читает act.txt («goto <N>») и переходит к N-му элементу
open(os.path.join(iso["intf"], "mvmix_act.lua"), "w", encoding="utf-8").write(r'''
local CMD = [[D:\Coding\PlayListVLS\test\e2e_beh\act.txt]]
pcall(function()
  while true do
    local f = io.open(CMD, "r")
    if f then
      local cmd = f:read("*l") or ""
      f:close()
      os.remove(CMD)
      local key = cmd:match("^goto%s+(%S+)$")
      if key then
        local ok, pl = pcall(vlc.playlist.get, "playlist", false)
        if ok and pl and pl.children then
          for _, it in ipairs(pl.children) do
            if tostring(it.path):find(key, 1, true) then vlc.playlist.gotoitem(it.id) break end
          end
        end
      end
    end
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
  end
end)
''')
vlc = vlciso.launch(["-I", "dummy", "--extraintf", "luaintf{intf=%s}:luaintf{intf=mvmix_obs}:luaintf{intf=mvmix_act}" % vlciso.ENGINE_INTF,
                     "--no-video", "--aout=dummy", "--file-logging", "--logmode", "text",
                     "--logfile", os.path.join(E, "vlc.log"), "--verbose", "1", FOREIGN],
                    iso["env"])
class VlcDied(Exception):
    pass
def tick():
    if vlc.poll() is not None:
        raise VlcDied("VLC завершился с кодом 0x%08X" % (vlc.returncode & 0xFFFFFFFF))
def rows():
    out = []
    for ln in open(OBS, encoding="utf-8", errors="replace"):
        r = ln.rstrip("\n").split("\t")
        if len(r) >= 6: out.append(r)
    return out
def playing():
    return [r for r in rows() if r[1] == "playing"]
def wait(pred, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        tick()
        r = pred()
        if r: return r
        time.sleep(0.2)
    return None
from urllib.parse import unquote
def name_of(r): return unquote(r[2]).rsplit("/", 1)[-1]
def first_id(r): return int(r[4])

try:
    # -------------------------------- 1) чужой файл при старте
    t0 = time.time()
    while not playing() and time.time() - t0 < 20:
        tick(); time.sleep(0.2)
    early = playing()
    rep(early and name_of(early[0]).lower() == "foreign clip.mp4" and early[0][5] == "1",
        "1: при старте играет чужой файл, плейлист не тронут (1 элемент)",
        "%s, элементов %s" % (name_of(early[0]) if early else None, early[0][5] if early else None))
    foreign_rows = []
    t0 = time.time()
    while time.time() - t0 < 5.5:               # пока чужой файл играет (7 с)
        tick(); foreign_rows += playing(); time.sleep(0.2)
    rep(all(int(r[5]) == 1 for r in foreign_rows), "1: во время чужого файла плейлист остаётся из 1 элемента",
        "размеры: %s" % sorted({int(r[5]) for r in foreign_rows}))
    rep(not os.path.exists(iso["result"]), "1: во время чужого файла ничего не размечается")
    taken = wait(lambda: [r for r in playing() if int(r[5]) == 3], 15)
    rep(taken is not None, "1: чужой файл закончился — автоплейлист включился (3 элемента)",
        "через %.1f с" % (time.time() - t0) if taken else "нет")
    rep(not os.path.exists(iso["result"]), "1: размеченных клипов пересборка не пишет (всё с метками)")

    # -------------------------------- 2) ручной переход во встроенном плейлисте
    KEYS = {"Loud%20Clip": 10.0, "Quiet%20Clip": 14.0, "D%20%26%20Co": 8.0}   # подстрока URI: длительность
    time.sleep(2)
    cur = playing()[-1]
    cur_key = next(k for k in KEYS if k in cur[2])
    target = "Quiet%20Clip" if cur_key != "Quiet%20Clip" else "Loud%20Clip"
    open(ACT, "w").write("goto " + target + "\n")
    jumped = wait(lambda: [r for r in playing() if target in r[2]], 6)
    rep(jumped is not None, "2: после ручного выбора играет выбранный клип (%s)" % target.replace("%20", " "))
    need = int((KEYS[target] - 2.5) * 1e6)
    reached = wait(lambda: [r for r in playing() if target in r[2] and int(r[3]) >= need], KEYS[target] + 6)
    rep(reached is not None, "2: выбранный клип играет до конца", "время %s с из %.0f" % (
        int(reached[-1][3]) / 1e6 if reached else None, KEYS[target]))
    f_before = first_id(playing()[-1])
    nxt = wait(lambda: [r for r in playing() if first_id(r) != f_before], 20)
    rep(nxt is not None, "2: после выбранного клипа плейлист продолжился (следующий проход)")
    stopped_rows = [r for r in rows() if r[1] == "stopped" and int(r[5]) == 3]
    rep(len(stopped_rows) <= 2, "2: состояния «stopped» между клипами почти нет", "строк: %d" % len(stopped_rows))

    # -------------------------------- 3) смена настроек из окна
    time.sleep(3)
    f2 = first_id(playing()[-1])
    text = open(CFG, encoding="utf-8").read().replace("window=10", "window=5")
    open(CFG, "w", encoding="utf-8").write(text)
    rebuilt = wait(lambda: [r for r in playing() if first_id(r) != f2], 15)
    rep(rebuilt is not None, "3: изменение mvmix.cfg подхвачено — пересборка без перезапуска VLC")
except VlcDied as e:
    rep(False, str(e))
finally:
    if vlc.poll() is None:
        vlc.kill(); vlc.wait(timeout=10)
    vlciso.stop_workers(iso["env"], iso["prof"])
print("\n== " + ("ПОВЕДЕНИЕ В VLC: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
