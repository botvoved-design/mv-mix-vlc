# -*- coding: utf-8 -*-
# vbs_check.py — проверка генератора VBS движка без запуска чего-либо.
# VBS создаёт НАСТОЯЩАЯ функция mvmix.lua (vbs_body), затем он выполняется
# консольным хостом cscript в «сухом» режиме: вместо sh.Run — печать
# собранной команды. Окна и диалоги не появляются.
# ВАЖНО: bash-команды в этом окружении теряют один уровень обратных слэшей,
# поэтому в Lua-тексте ниже пути записаны в [[...]] без экранирования.
# usage: python -I vbs_check.py
import os, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
INTF = os.path.join(os.environ["APPDATA"], "vlc", "lua", "intf")
VLC = r"C:\Program Files\VideoLAN\VLC\vlc.exe"

LUA = r'''
MVMIX_TEST = true
local ok, M = pcall(dofile, [[D:\Coding\PlayListVLS\mvmix.lua]])
local dir = [[D:\Coding\PlayListVLS\test]] .. "\\"
local f = io.open(dir .. "vbs_a.txt", "wb")
f:write(M.vbs_body([[\vlc\mvmix\mvmix_tag.ps1]], "mvmix_work")); f:close()
local g = io.open(dir .. "vbs_b.txt", "wb")
g:write(M.vbs_body([[\vlc\mvmix_first.ps1]], nil)); g:close()
local h = io.open(dir .. "vbs_ok.txt", "wb"); h:write(tostring(ok)); h:close()
'''
okf = os.path.join(T, "vbs_ok.txt")
for n in ("vbs_ok.txt", "vbs_a.txt", "vbs_b.txt"):
    if os.path.exists(os.path.join(T, n)):
        os.remove(os.path.join(T, n))
probe = os.path.join(INTF, "mvmix_vbscheck.lua")
open(probe, "w", encoding="utf-8").write(LUA)
p = subprocess.Popen([VLC, "-I", "dummy", "--extraintf", "luaintf{intf=mvmix_vbscheck}",
                      "--no-audio", "--no-video"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        if os.path.exists(okf):
            break
        time.sleep(0.25)
finally:
    p.kill()
    p.wait(timeout=10)
    os.remove(probe)
time.sleep(0.3)
print("mvmix.lua загружен:", open(okf, encoding="utf-8").read())

def dry(name, src):
    """сухой прогон: sh.Run заменяется на печать команды"""
    assert src.count("\r\nsh.Run c, 0, False") == 1, "не найдена строка запуска"
    bad = [c for c in src if ord(c) < 32 and c not in "\r\n"]
    src = src.replace("\r\nsh.Run c, 0, False",
                      '\r\nWScript.Echo "CMD: " & c\r\nWScript.Echo "ARG: " '
                      '& sh.Environment("PROCESS")("MVMIX_ARG")')
    src = "On Error Resume Next\r\n" + src
    src += '\r\nIf Err.Number <> 0 Then WScript.Echo "VBS-ERROR " & Err.Number & ": " & Err.Description\r\n'
    vbs = os.path.join(T, name + ".vbs")
    out = os.path.join(T, name + ".out")
    open(vbs, "wb").write(b"\xff\xfe" + src.encode("utf-16-le"))   # как движок: UTF-16LE + BOM
    with open(out, "wb") as of:
        rc = subprocess.run(["cscript", "//nologo", vbs], stdout=of, stderr=subprocess.STDOUT).returncode
    text = open(out, encoding="utf-8", errors="replace").read().strip()
    os.remove(vbs); os.remove(out)
    print(f"--- {name}: rc={rc}, управляющих символов вне CR/LF: {len(bad)}")
    for ln in text.splitlines():
        print("   ", ln)

for name, f in (("tag", "vbs_a.txt"), ("first-run", "vbs_b.txt")):
    src = open(os.path.join(T, f), encoding="utf-8", newline="").read()   # без перевода CRLF -> LF
    os.remove(os.path.join(T, f))
    dry(name, src)
os.remove(okf)
