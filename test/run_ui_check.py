# -*- coding: utf-8 -*-
# run_ui_check.py — запуск теста окна настроек (test\ui_check.lua) в headless VLC.
# Предполагает, что test\tagtmp2 подготовлен run_tags_check.py.
# usage: python -I run_ui_check.py
import os, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
INTF = os.path.join(os.environ["APPDATA"], "vlc", "lua", "intf")
VLC = r"C:\Program Files\VideoLAN\VLC\vlc.exe"
probe = os.path.join(INTF, "mvmix_uicheck.lua")
open(probe, "w", encoding="utf-8").write(open(os.path.join(T, "ui_check.lua"), encoding="utf-8").read())
res = os.path.join(T, "ui-check-result.txt")
if os.path.exists(res): os.remove(res)
p = subprocess.Popen([VLC, "-I", "dummy", "--extraintf", "luaintf{intf=mvmix_uicheck}",
                      "--no-audio", "--no-video"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(160):
    if os.path.exists(res): break
    time.sleep(0.25)
p.kill(); p.wait(timeout=10); os.remove(probe); time.sleep(0.3)
if os.path.exists(res):
    text = open(res, encoding="utf-8").read()
    print(text)
    sys.exit(0 if "ВСЕ ТЕСТЫ ПРОЙДЕНЫ" in text and "FAIL" not in text else 1)
print("(нет результата)")
sys.exit(1)
