# -*- coding: utf-8 -*-
# probe_cyr.py — зонд: как VLC 3.0.24 (Lua) обращается с кириллицей в путях.
# Проверяются именно те операции, которые делает движок MV Mix:
#   vlc.io.open (запись/чтение), vlc.io.mkdir, vlc.io.readdir,
#   os.execute с %APPDATA% (так движок запускает wscript);
#   для сравнения — стандартный io.open (движок им не пользуется) и загрузка
#   Lua-скриптов из VLC_DATA_PATH с кириллицей (так делает только тестовый стенд).
# Реальный профиль не трогается: luaintf из командной строки заменяет настроенный.
# usage: python -I probe_cyr.py
import os, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import vlciso
vlciso.suppress_error_ui()

ROOT = os.path.join(T, "cyr_probe")
CYR = os.path.join(ROOT, "Кириллический путь")
ASCII = os.path.join(ROOT, "ascii")
CLIPDIR = os.path.join(ROOT, "Папка клипов")
os.makedirs(CYR, exist_ok=True)
os.makedirs(CLIPDIR, exist_ok=True)
with open(os.path.join(CLIPDIR, "Кино - Группа крови.mp4"), "wb") as f:
    f.write(b"x")
with open(os.path.join(CYR, "готовый.txt"), "wb") as f:
    f.write(b"content")

PROBE = r'''
local log = {}
local function say(s) log[#log + 1] = tostring(s) end
local function w(path, text)
  local ok, f = pcall(vlc.io.open, path, "wb")
  if not ok or not f then return "ОШИБКА: " .. tostring(f) end
  f:write(text); f:close()
  return "ok"
end
say("vlc.io.open -> ASCII-путь: " .. w([[%(a)s]], "ok"))
say("vlc.io.open -> кириллический каталог: " .. w([[%(c1)s]], "ok"))
say("vlc.io.open -> кириллическое имя файла: " .. w([[%(c2)s]], "ok"))
local okr, r = pcall(vlc.io.open, [[%(c0)s]], "rb")
say("vlc.io.open чтение кириллического пути: " .. (okr and r and tostring(r:read("*a")) or "ОШИБКА " .. tostring(r)))
if r then r:close() end
say("vlc.io.mkdir кириллический каталог: " .. tostring(pcall(vlc.io.mkdir, [[%(c3)s]], "0755")))
local okd, d = pcall(vlc.io.readdir, [[%(dir)s]])
say("vlc.io.readdir папка «Папка клипов»: " .. (okd and d and table.concat(d, ", ") or "ОШИБКА " .. tostring(d)))
local oks, s = pcall(io.open, [[%(c4)s]], "wb")
if oks and s then s:write("ok"); s:close(); say("стандартный io.open -> кириллица: ok (неожиданно)") else say("стандартный io.open -> кириллица: не пишет (ожидается; движок им не пользуется)") end
say("os.execute с %%APPDATA%%: " .. tostring(os.execute('cmd /c echo ok> "%%APPDATA%%\\vlc_probe.txt"')))
say("configdir: " .. tostring(vlc.config.configdir))
local okw, out = pcall(vlc.io.open, [[%(out)s]], "wb")
if okw and out then out:write(table.concat(log, "\n")); out:close() end
while true do vlc.misc.mwait(vlc.misc.mdate() + 1000000) end
'''

def run(name, data_dir, appdata):
    intf = os.path.join(data_dir, "lua", "intf")
    os.makedirs(intf, exist_ok=True)
    out = os.path.join(ROOT, "report.txt")
    params = {
        "a": os.path.join(ROOT, "ascii_out.txt").replace("/", "\\"),
        "c1": os.path.join(CYR, "запись_1.txt").replace("/", "\\"),
        "c2": os.path.join(ROOT, "Кириллическое имя.txt").replace("/", "\\"),
        "c3": os.path.join(CYR, "новый каталог").replace("/", "\\"),
        "c0": os.path.join(CYR, "готовый.txt").replace("/", "\\"),
        "c4": os.path.join(CYR, "запись_std.txt").replace("/", "\\"),
        "dir": CLIPDIR.replace("/", "\\"),
        "out": out.replace("/", "\\"),
    }
    for k in ("a", "c1", "c2", "c4"):
        if os.path.exists(params[k]): os.remove(params[k])
    if os.path.exists(out): os.remove(out)
    with open(os.path.join(intf, "probe.lua"), "w", encoding="utf-8") as f:
        f.write(PROBE % params)
    env = dict(os.environ)
    env["VLC_DATA_PATH"] = data_dir
    env["APPDATA"] = appdata
    p = subprocess.Popen([vlciso.VLC, "-I", "dummy", "--extraintf", "luaintf{intf=probe}",
                          "--no-video", "--aout=dummy"], env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(6)
    alive = p.poll() is None
    if alive:
        p.kill(); p.wait(timeout=10)
    print("== " + name)
    if os.path.exists(out):
        for ln in open(out, encoding="utf-8", errors="replace").read().splitlines():
            print("   " + ln)
    else:
        print("   скрипт не загрузился (отчёт не создан)")
    probe_file = os.path.join(appdata, "vlc_probe.txt")
    print("   файл, созданный через cmd %%APPDATA%% в каталоге APPDATA: " + ("есть" if os.path.exists(probe_file) else "НЕТ"))
    if os.path.exists(probe_file): os.remove(probe_file)

run("A: VLC_DATA_PATH с кириллицей (только тестовый стенд так делает)", CYR, CYR)
run("B: VLC_DATA_PATH ASCII, APPDATA с кириллицей и пробелом — как профиль «Иван Петров»", ASCII, CYR)
