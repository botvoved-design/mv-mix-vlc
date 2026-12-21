# -*- coding: utf-8 -*-
# e2e_behavior.py — поведение плагина в VLC (изолированный профиль):
#   1) VLC запущен с чужим файлом: плагин не вмешивается, ничего не размечает,
#      и после чужого файла автоплейлист сам НЕ включается — его запускает
#      команда из окна настроек;
#   2) ручной переход во встроенном плейлисте (gotoitem на 3-й клип) — клип
#      играет до конца, затем плейлист продолжается (конец прохода → новый проход);
#   3) свой файл, открытый в окне во время плейлиста (как перетаскивание):
#      играет до конца, автоплейлист после него сам не включается, команда из
#      окна запускает его снова;
#   4) смена настроек (окно пишет mvmix.cfg) — автоматическая пересборка.
# VLC: --no-video, --aout=dummy (без окна и звука). Тестовый VLC читает
# настоящий vlcrc машины (каталог конфигурации VLC не перенаправляется), а в нём
# бывает включён «Повтор» — поэтому --no-loop: чужой файл играет один раз.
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
MARKER = os.path.join(iso["prof"], "mvmix.reload")               # команда из окна настроек
iso["put_cfg"](["folder=" + CLIPS, "window=10", "poll=2", "recursive=no", "folder_sync=no",
                "hide_track_title=yes", "fixed_video_window=yes", "restart_on_stop=yes",
                "target_lufs=-16", ""])
OBS = os.path.join(E, "obs.tsv")
ACT = os.path.join(E, "act.txt")
vlciso.write_observer(iso["intf"], OBS)
# исполнитель команд теста: читает act.txt
#   «goto <ключ>»            — перейти к элементу плейлиста (ручной выбор в списке)
#   «playforeign <путь>»     — открыть свой файл (как перетаскивание в окно)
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
      local path = cmd:match("^playforeign%s+(.+)$")
      if path then
        -- VLC при перетаскивании заменяет плейлист открытым файлом
        pcall(vlc.playlist.clear)
        local ok, uri = pcall(vlc.strings.make_uri, path)
        if ok and uri then
          pcall(vlc.playlist.enqueue, {{ path = uri }})
          local ok2, pl = pcall(vlc.playlist.get, "playlist", false)
          if ok2 and pl and pl.children and pl.children[1] then
            vlc.playlist.gotoitem(pl.children[1].id)
          end
        end
      end
    end
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
  end
end)
''')
vlc = vlciso.launch(["-I", "dummy", "--extraintf", "luaintf{intf=%s}:luaintf{intf=mvmix_obs}:luaintf{intf=mvmix_act}" % vlciso.ENGINE_INTF,
                     "--no-video", "--aout=dummy", "--no-loop", "--file-logging", "--logmode", "text",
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
def rows_between(t_from):
    """строки наблюдателя позже отметки t_from (мс)"""
    return [r for r in rows() if float(r[0]) > t_from]
def playing_since(t_from):
    return [r for r in rows_between(t_from) if r[1] == "playing"]
def last_ms():
    """отметка самой свежей строки наблюдателя (мс)"""
    return max((float(r[0]) for r in rows()), default=0.0)
def dur(path):
    """самая короткая дорожка клипа, секунды (ffprobe): у тестовых фрагментов
    звук длиннее видео (7 и 6 с), и VLC заканчивает ввод по короткой"""
    import subprocess
    r = subprocess.run([os.path.join(os.path.dirname(vlciso.FFM), "ffprobe.exe"), "-v", "error", "-show_entries",
                        "stream=duration", "-of", "csv=p=0", path], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    ds = [float(x) for x in r.stdout.decode("utf-8", "replace").split() if x.strip()]
    return min(ds) if ds else 0.0
def foreign_finished(since, timeout=30):
    """чужой файл, запущенный после отметки since, доиграл до конца (не
    прерывался): отметка его последней играющей строки | None. Должно быть
    сыграно не меньше 90% дорожки"""
    need = int(dur(FOREIGN) * 0.9 * 1e6)
    t0 = time.time()
    while time.time() - t0 < timeout:
        tick()
        fr = [r for r in playing_since(since) if "Foreign" in r[2]]
        ms = max((float(r[0]) for r in fr), default=0.0)
        if ms and max(int(r[3]) for r in fr) >= need and len(rows_between(ms)) >= 10:
            return ms
        time.sleep(0.2)
    return None
def stayed_off(ms):
    """9 с после отметки ms (не меньше четырёх шагов движка) ничего нашего не играло"""
    time.sleep(9)
    return not [r for r in rows_between(ms) if r[1] == "playing" and "Foreign" not in r[2]]
from urllib.parse import unquote
def name_of(r): return unquote(r[2]).rsplit("/", 1)[-1]
def first_id(r): return int(r[4])

try:
    # -------------------------------- 1) чужой файл при старте: автоплейлист после него не включается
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
    f_end = foreign_finished(0)
    rep(f_end is not None, "1: чужой файл доиграл до конца (его не прерывали)")
    rep(f_end is not None and stayed_off(f_end), "1: после чужого файла автоплейлист сам не включается")
    open(MARKER, "wb").write(b"rebuild\r\n")
    taken = wait(lambda: [r for r in playing() if int(r[5]) == 3], 15)
    rep(taken is not None, "1: команда из окна настроек включает автоплейлист (3 элемента)")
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

    # -------------------------------- 3) свой файл, открытый в окне во время плейлиста
    time.sleep(3)
    s3 = last_ms()                      # считаем только то, что случится после команды
    open(ACT, "w", encoding="utf-8").write("playforeign " + FOREIGN + "\n")
    f_play = wait(lambda: [r for r in playing_since(s3) if "Foreign" in r[2]], 8)
    rep(f_play is not None, "3: открытый пользователем файл играет")
    f_rows = [r for r in playing_since(s3) if "Foreign" in r[2]]
    rep(f_play and all(int(r[5]) == 1 for r in f_rows), "3: плейлист заменён одним файлом, движок его не трогает",
        "размеры: %s" % sorted({int(r[5]) for r in f_rows}))
    f_end3 = foreign_finished(s3)
    rep(f_end3 is not None, "3: файл доиграл до конца (его не прерывали)")
    rep(f_end3 is not None and stayed_off(f_end3), "3: после чужого файла автоплейлист сам не включается")
    open(MARKER, "wb").write(b"rebuild\r\n")
    back = wait(lambda: [r for r in playing() if int(r[5]) == 3], 15)
    rep(back is not None, "3: команда из окна настроек снова запускает автоплейлист (3 элемента)")

    # -------------------------------- 4) смена настроек из окна
    time.sleep(3)
    f2 = first_id(playing()[-1])
    text = open(CFG, encoding="utf-8").read().replace("window=10", "window=5")
    open(CFG, "w", encoding="utf-8").write(text)
    rebuilt = wait(lambda: [r for r in playing() if first_id(r) != f2], 15)
    rep(rebuilt is not None, "4: изменение mvmix.cfg подхвачено — пересборка без перезапуска VLC")
except VlcDied as e:
    rep(False, str(e))
finally:
    if vlc.poll() is None:
        vlc.kill(); vlc.wait(timeout=10)
    vlciso.stop_workers(iso["env"], iso["prof"])
print("\n== " + ("ПОВЕДЕНИЕ В VLC: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
