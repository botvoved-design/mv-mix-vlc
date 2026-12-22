# -*- coding: utf-8 -*-
# menu_check.py — пункт меню «Вид — MV Mix» появляется только в VLC, запущенном
# ярлыком «MV Mix».
# VLC ищет расширения (скрипты для меню «Вид») в трёх местах: папка профиля
# (%APPDATA%\vlc\lua\extensions), папка самой VLC и каталог данных из переменной
# окружения VLC_DATA_PATH. Установщик кладёт окно настроек только в каталог
# данных MV Mix (mvmix\data), а сценарий ярлыка задаёт эту переменную — значит,
# обычный VLC расширение не видит и пункта в меню не показывает.
# Проверка на настоящем VLC с интерфейсом Qt, свёрнутым в панель задач, без
# видео и звука; процесс снимается по PID (настройки профиля не пишутся):
#   A) каталог данных без окна настроек — расширение не сканируется;
#   B) окно настроек в каталоге данных — VLC его сканирует и регистрирует;
#   C) контроль: сломанный скрипт рядом регистрируется с ошибкой — значит,
#      в случае B пункт действительно появился, а не промолчал.
# Журнал VLC дочитывается до конца: тестовый скрипт mvmix_flush «прокачивает»
# буфер файла журнала (4 КБ).
# usage: python -I menu_check.py
import os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlciso
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(T, "e2e_menu")              # путь латиницей: VLC_DATA_PATH кириллицу не читает
UI = os.path.join(vlciso.PROJECT, "mvmix_ui.lua")
FLUSH = r'''
vlc.misc.mwait(vlc.misc.mdate() + 4000000)   -- 4 c: Qt успевает просканировать расширения
for i = 1, 400 do vlc.msg.dbg("[mvmix_flush] " .. i) end
'''
results = []
def rep(ok, text, extra=""):
    results.append(ok); print(("  OK   " if ok else "  FAIL ") + text + (("  [%s]" % extra) if extra else ""), flush=True)

def case(name, files):
    shutil.rmtree(ROOT, ignore_errors=True)
    data = os.path.join(ROOT, "data")
    os.makedirs(os.path.join(data, "lua", "intf"))
    with open(os.path.join(data, "lua", "intf", "mvmix_flush.lua"), "w", encoding="utf-8") as f:
        f.write(FLUSH)
    for rel, text in files:
        p = os.path.join(data, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
    log = os.path.join(ROOT, "vlc.log")
    env = dict(os.environ); env["VLC_DATA_PATH"] = data
    p = subprocess.Popen([vlciso.VLC, "-I", "qt", "--qt-start-minimized", "--no-video", "--aout=dummy", "--no-loop",
                          "--no-one-instance", "--no-qt-privacy-ask", "--no-qt-updates-notif", "--no-qt-recentplay",
                          "--extraintf", "luaintf{intf=mvmix_flush}", "-vv", "--file-logging", "--logfile=" + log],
                         env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(9)
    alive = p.poll() is None
    if alive: p.kill()
    p.wait()
    txt = vlciso.read_text(log)
    lines = txt.splitlines()
    rep("[mvmix_flush] 200" in txt, "%s: журнал VLC дочитан до конца, Qt расширения просканировал" % name)
    return lines, alive

print("== A. каталог данных без окна настроек ==")
lines, alive = case("A", [])
rep(alive, "A: VLC с интерфейсом Qt дожил до конца опроса")
# считаем только строки про ТЕСТОВЫЙ каталог данных: копия прежней версии в
# реальном профиле (%APPDATA%\vlc\lua\extensions) — не предмет этой проверки,
# её снимает установщик
legacy = [l for l in lines if "mvmix_ui" in l and "e2e_menu" not in l and "extensions" in l]
rep(not any("mvmix_ui" in l and "e2e_menu" in l for l in lines), "A: окно настроек не сканируется — пункта в меню «Вид» нет")
if legacy:
    print("       (в реальном профиле лежит копия окна настроек прежней версии — её уберёт установщик)")

print("== B. окно настроек в каталоге данных ==")
ui_src = open(UI, encoding="utf-8").read()
lines, alive = case("B", [(os.path.join("lua", "extensions", "mvmix_ui.lua"), ui_src)])
about = [l for l in lines if "mvmix_ui" in l]
rep(alive, "B: VLC с интерфейсом Qt дожил до конца опроса")
rep(any("Scanning Lua script" in l and "mvmix_ui.lua" in l for l in about), "B: Qt сканирует mvmix_ui.lua из каталога данных",
    about[:2] or lines[-3:])
rep(any("has the following capability flags" in l for l in about), "B: расширение зарегистрировано — пункт «MV Mix» есть в меню «Вид»",
    about[-2:] or "")
rep(not any(("warn" in l.lower() or "error" in l.lower()) for l in about), "B: при сканировании окна настроек нет предупреждений",
    [l for l in about if "warn" in l.lower() or "error" in l.lower()][:2])

print("== C. контроль: сломанный скрипт рядом ==")
lines, alive = case("C", [(os.path.join("lua", "extensions", "mvmix_ui.lua"), ui_src),
                          (os.path.join("lua", "extensions", "zz_broken.lua"), "-- скрипт ничего не возвращает\n")])
bad = [l for l in lines if "zz_broken" in l]
rep(alive and any("warning" in l.lower() or "error" in l.lower() for l in bad),
    "C: неработающее расширение регистрируется с ошибкой в журнале — проверка B различает успех и сбой",
    [l[:200] for l in bad][:4] or "")
rep(any("mvmix_ui" in l and "has the following capability flags" in l for l in lines), "C: окно настроек рядом со сломанным по-прежнему регистрируется")

shutil.rmtree(ROOT, ignore_errors=True)
print("\n== " + ("МЕНЮ «ВИД — MV MIX»: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
