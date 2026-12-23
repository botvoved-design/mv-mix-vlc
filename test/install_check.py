# -*- coding: utf-8 -*-
# install_check.py — проверка установщика и удаления MV Mix (install.ps1 /
# uninstall.ps1) без касания реального профиля: всё ставится в test\inst_tmp.
#   1) тихая установка в пустой профиль: движок и окно настроек — в каталоге
#      данных mvmix\data (в папках самого VLC их нет), сценарий запуска,
#      ярлык ведёт на сценарий, vlcrc НЕ создаётся;
#   2) установка поверх старой версии: автозапуск в vlcrc убран, свои настройки
#      целы, файлы прежней версии убраны из папок VLC; повторная установка
#      чистый vlcrc не переписывает;
#   3) отказы: VLC запущен; VLC не 3.x; нет файлов рядом с установщиком;
#      VLC не найден;
#   4) окно установки (за пределами экрана): прогресс дошёл до 100, окно не
#      закрылось само, кнопки в конечном состоянии;
#   5) ярлык «в деле»: команда ярлыка запускает сценарий, тот открывает VLC
#      (подставной, записывает окружение) с каталогом данных MV Mix;
#   6) тихое удаление: файлы (в том числе прежней версии), ярлык и журнал
#      убраны, остаток автозапуска в vlcrc убран, прочее сохранено;
#   7) окно удаления — то же.
# Установщик запускается из папки комплекта (tools/build_release.py); другая
# папка — переменной окружения MV_TEST_KIT (test\mk_kit_tmp.py — черновой
# комплект из исходников, до сборки настоящего).
# usage: python -I install_check.py
import os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlciso
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
P = vlciso.kit_dir()   # папка комплекта
ROOT = os.path.join(T, "inst_tmp")
VLC = r"C:\Program Files\VideoLAN\VLC\vlc.exe"
# ключи, которые прежние версии установщика писали в vlcrc
OLD_KEYS = ["video-title-show=0", "qt-video-autoresize=0", "qt-continue=0", "audio-replay-gain-mode=album",
            "audio-replay-gain-default=-5", "audio-replay-gain-preamp=0", "audio-replay-gain-peak-protection=1"]
# файлы прежних версий в папках самого VLC
LEGACY = [os.path.join("lua", "intf", "mvmix.lua"), os.path.join("lua", "extensions", "mvmix_ui.lua"),
          os.path.join("lua", "extensions", "mvmix_playlist.lua")]
results = []
def rep(ok, text, extra=""):
    results.append(ok); print(("  OK   " if ok else "  FAIL ") + text + (("  [%s]" % extra) if extra else ""), flush=True)
def ps(script, *args):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(P, script), *args],
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=300)
    return r.returncode, (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).strip()

def lnk_props(lnk):
    """свойства ярлыка: TARGET, ARGS, STYLE, ICON, WORK"""
    cmd = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%s'); "
           "'TARGET=' + $s.TargetPath; 'ARGS=' + $s.Arguments; 'STYLE=' + $s.WindowStyle; "
           "'ICON=' + $s.IconLocation; 'WORK=' + $s.WorkingDirectory") % lnk.replace("'", "''")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    out = r.stdout.decode("oem", "replace")      # консоль Windows: 8-битная кодовая страница
    return dict(l.split("=", 1) for l in out.splitlines() if "=" in l)

def active(path, key):
    try:
        return [l.split("=", 1)[1].strip() for l in open(path, encoding="utf-8", errors="replace")
                if l.startswith(key + "=")]
    except OSError:
        return None

def write(path, lines):
    open(path, "w", encoding="utf-8", newline="").write("\n".join(lines))

shutil.rmtree(ROOT, ignore_errors=True)
AD = os.path.join(ROOT, "appdata"); DESK = os.path.join(ROOT, "desktop")
os.makedirs(DESK)
vlcdir = os.path.join(AD, "vlc")
data = os.path.join(vlcdir, "mvmix", "data")
launcher = os.path.join(vlcdir, "mvmix", "mvmix_launch.ps1")
common = ["-AppData", AD, "-Desktop", DESK, "-VlcExe", VLC]

# --- 1) тихая установка в пустой профиль
rc, out = ps("install.ps1", "-Silent", *common)
rep(rc == 0 and "Готово" in out, "1: тихая установка завершилась", out[-160:])
files = {
    "движок": os.path.join(data, "lua", "intf", "mvmix.lua"),
    "окно настроек": os.path.join(data, "lua", "extensions", "mvmix_ui.lua"),
    "сценарий запуска": launcher,
    "рабочий процесс": os.path.join(vlcdir, "mvmix", "mvmix_tag.ps1"),
    "переконтейнеривание": os.path.join(vlcdir, "mvmix", "mvmix_remux.ps1"),
    "ffmpeg.exe": os.path.join(vlcdir, "mvmix", "ffmpeg.exe"),
}
rep(all(os.path.exists(f) for f in files.values()), "1: все файлы на месте", [k for k, f in files.items() if not os.path.exists(f)])
rep(os.path.getsize(files["ffmpeg.exe"]) == os.path.getsize(os.path.join(P, "ffmpeg.exe")), "1: ffmpeg.exe скопирован целиком")
rep(open(files["движок"], "rb").read() == open(os.path.join(P, "mvmix.lua"), "rb").read(), "1: движок — точная копия")
rep(open(files["окно настроек"], "rb").read() == open(os.path.join(P, "mvmix_ui.lua"), "rb").read(), "1: окно настроек — точная копия")
rep(not any(os.path.exists(os.path.join(vlcdir, rel)) for rel in LEGACY) and not os.path.exists(os.path.join(vlcdir, "lua", "extensions", "mvmix_ui.lua")),
    "1: в папках самого VLC (lua\\intf, lua\\extensions) файлов MV Mix нет")
rep(open(launcher, "rb").read() == open(os.path.join(P, "mvmix_launch.ps1"), "rb").read(), "1: сценарий запуска — точная копия")
vlcrc = os.path.join(vlcdir, "vlcrc")
rep(not os.path.exists(vlcrc), "1: vlcrc не создан — обычный VLC не тронут")
rep(not os.path.exists(os.path.join(vlcdir, "mvmix.cfg")), "1: конфиг с пустой папкой движок создаст сам при первом запуске")
lnk = os.path.join(DESK, "MV Mix.lnk")
props = lnk_props(lnk)
want_args = '-NoProfile -ExecutionPolicy Bypass -File "%s" -Vlc "%s"' % (launcher, VLC)
rep(os.path.exists(lnk) and props.get("ARGS") == want_args, "1: ярлык «MV Mix» ведёт на сценарий запуска (VLC + каталог данных MV Mix)", props.get("ARGS"))
rep(props.get("TARGET", "").lower() == os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe").lower(),
    "1: ярлык запускает PowerShell", props.get("TARGET"))
rep(props.get("STYLE") == "7", "1: окно сценария свернуто", props.get("STYLE"))
rep(props.get("ICON", "").lower() == (VLC + ",0").lower() and props.get("WORK", "").lower() == os.path.dirname(VLC).lower(), "1: значок VLC, рабочая папка — папка VLC")
rep("ярлыком" in out and "Вид — MV Mix" in out and "нет ни движка, ни пункта" in out, "1: установщик объясняет: запуск ярлыком, обычный VLC без движка и пункта меню")
rep("спросит папку" in out, "1: без конфига установщик предупреждает, что папку спросит при первом запуске")

# --- 2) установка поверх старой версии: автозапуск в vlcrc убран, свои настройки целы,
# файлы прежней версии убраны из папок VLC
backup = os.path.join(vlcdir, "vlcrc.mvmix-orig")
mine = ["[qt]", "extraintf=rc", "qt-continue=1", "", "my-own-setting=42"]
os.makedirs(vlcdir, exist_ok=True)
write(vlcrc, mine + ["# --- MV Mix begin ---", "extraintf=rc:luaintf{intf=mvmix}", "lua-intf=mvmix"] + OLD_KEYS
      + ["# --- MV Mix end ---", ""])
write(backup, mine)
write(os.path.join(vlcdir, "mvmix.cfg"), ["folder=D:/Music", ""])    # у пользователя уже есть настройки
for rel in LEGACY:                       # как лежали файлы до 1.0.2
    p = os.path.join(vlcdir, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write("--[[ старый файл ]]\n")
rc, out = ps("install.ps1", "-Silent", *common)
rep(rc == 0, "2: установка поверх старой версии завершилась", out[-160:])
rep(active(vlcrc, "extraintf") == ["rc"] and not active(vlcrc, "lua-intf") and active(vlcrc, "qt-continue") == ["1"]
    and active(vlcrc, "my-own-setting") == ["42"] and "MV Mix" not in open(vlcrc, encoding="utf-8").read()
    and not os.path.exists(backup),
    "2: автозапуск старой версии убран из vlcrc, настройки пользователя вернулись",
    "%s / %s / %s" % (active(vlcrc, "extraintf"), active(vlcrc, "lua-intf"), active(vlcrc, "qt-continue")))
rep("autostart removed" in out, "2: журнал установки сообщает об очистке")
rep(not any(os.path.exists(os.path.join(vlcdir, rel)) for rel in LEGACY) and all(os.path.exists(f) for f in files.values()),
    "2: файлы прежней версии убраны из папок VLC, новые на месте")
rep(out.count("Убран файл прежней версии") == 3, "2: журнал установки перечисляет убранные файлы")
rep("из прежних настроек" in out and "спросит папку" not in out, "2: с готовым конфигом установщик не обещает вопрос про папку")
before = open(vlcrc, "rb").read()
rc, out = ps("install.ps1", "-Silent", *common)
rep(rc == 0 and open(vlcrc, "rb").read() == before and "not touched" in out, "2: повторная установка чистый vlcrc не переписывает", out[-120:])

# --- 3) отказы
fake = os.path.join(ROOT, "vlc.exe")
shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "ping.exe"), fake)
p = subprocess.Popen([fake, "-n", "40", "127.0.0.1"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.5)
try:
    rc, out = ps("install.ps1", "-Silent", *common)
    rep(rc == 1 and "VLC запущен" in out, "3: при запущенном VLC установка отказывает", out[-120:])
finally:
    p.kill(); p.wait()
rc, out = ps("install.ps1", "-Silent", "-AppData", AD, "-Desktop", DESK, "-VlcExe", os.path.join(os.environ["SystemRoot"], "System32", "notepad.exe"))
rep(rc == 1 and "3.0.24 или новее" in out, "3: VLC не 3.x — отказ", out[-140:])
# --- 3b) условие версии: VLC 3.0.24 или новее (в рамках 3.x).
# Фальшивые vlc.exe с заданной версией файла (пустая сборка csc): установщик
# читает только версию и не запускает его.
CSC = vlciso.CSC
def fake_vlc(ver):
    exe = os.path.join(ROOT, "vlc_" + ver + ".exe")
    src = os.path.join(ROOT, "v_" + ver + ".cs")
    with open(src, "w") as f:
        f.write('using System.Reflection;\n[assembly: AssemblyVersion("%s.0")]\n[assembly: AssemblyFileVersion("%s.0")]\n'
                'static class P { static void Main() {} }\n' % (ver, ver))
    r = subprocess.run([CSC, "-nologo", "-target:winexe", "-out:" + exe, src], capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0 and os.path.exists(exe), (r.stdout + r.stderr).decode("utf-8", "replace")
    return exe
if os.path.exists(CSC):
    for ver, wanted in (("3.0.23", False), ("3.0.2", False), ("4.0.0", False), ("3.0.24", True), ("3.1.0", True)):
        rc, out = ps("install.ps1", "-Silent", "-AppData", AD, "-Desktop", DESK, "-VlcExe", fake_vlc(ver))
        if wanted:
            rep(rc == 0, "3b: VLC %s — установка разрешена" % ver, out[-120:])
        else:
            rep(rc == 1 and "3.0.24 или новее" in out, "3b: VLC %s — отказ" % ver, out[-140:])
else:
    print("  SKIP 3b: нет csc.exe — условие версии не проверено")
lone = os.path.join(ROOT, "lone"); os.makedirs(lone)
shutil.copyfile(os.path.join(P, "install.ps1"), os.path.join(lone, "install.ps1"))
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(lone, "install.ps1"), "-Silent", *common],
                   capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
out = r.stdout.decode("utf-8", "replace").strip()
rep(r.returncode == 1 and "mvmix.lua" in out, "3: нет файлов рядом с установщиком — отказ", out[-120:])
# одного сценария запуска нет: отказ с его именем
shutil.rmtree(lone); os.makedirs(os.path.join(lone, "licenses"))
for n in ("install.ps1", "mvmix.lua", "mvmix_ui.lua", "mvmix_tag.ps1", "mvmix_remux.ps1", "mvmix_setup.ps1", "uninstall.ps1", "install.bat", "uninstall.bat"):
    shutil.copyfile(os.path.join(P, n), os.path.join(lone, n))
rc, out = vlciso.run_ps(os.path.join(lone, "install.ps1"), "-Silent", *common)
rep(rc == 1 and "mvmix_launch.ps1" in out, "3: нет сценария запуска рядом с установщиком — отказ", out[-140:])
# VLC не найден: установка проходит с предупреждением, но без ярлыка —
# автоплейлист включить нечем
os.remove(lnk)
rc, out = ps("install.ps1", "-Silent", "-AppData", AD, "-Desktop", DESK, "-VlcExe", os.path.join(ROOT, "no_such_vlc.exe"))
rep(rc == 0 and "VLC не найден" in out and "ярлык «MV Mix» не создан" in out and not os.path.exists(lnk),
    "3: VLC не найден — установка с предупреждением, без ярлыка", out[-160:])

# --- 4) окно установки за пределами экрана
shutil.rmtree(vlcdir)
if os.path.exists(lnk): os.remove(lnk)
rep4 = os.path.join(ROOT, "selftest_install.txt")
if os.path.exists(rep4): os.remove(rep4)
rc, out = ps("install.ps1", "-SelfTest", "-ReportFile", rep4, *common)
lines = dict(l.split("=", 1) for l in open(rep4, encoding="utf-8").read().splitlines() if "=" in l)
rep(rc == 0 and lines.get("result") == "0" and lines.get("progress") == "100", "4: окно: установка выполнена, прогресс 100%", str(lines))
rep(lines.get("install_enabled") == "False" and lines.get("install_text") == "Установлено", "4: окно: кнопка «Установлено» (недоступна), окно не закрывалось само")
rep(lines.get("launch_enabled") == "True" and int(lines.get("log_lines", "0")) >= 3, "4: окно: «Запустить VLC» доступна, журнал заполнен",
    "log_lines=%s" % lines.get("log_lines"))
rep(os.path.exists(files["движок"]) and os.path.exists(lnk) and not os.path.exists(vlcrc), "4: окно: файлы и ярлык созданы, vlcrc не появлялся")

# --- 5) ярлык в деле: другой профиль, «VLC» — подставной (записывает окружение и аргументы)
AD2 = os.path.join(ROOT, "appdata2"); DESK2 = os.path.join(ROOT, "desktop2"); os.makedirs(DESK2)
stub_dir = vlciso.build_stub("install")
stub_exe = os.path.join(stub_dir, "vlc.exe")
rc, out = ps("install.ps1", "-Silent", "-AppData", AD2, "-Desktop", DESK2, "-VlcExe", stub_exe)
props = lnk_props(os.path.join(DESK2, "MV Mix.lnk"))
rep(rc == 0 and props.get("ARGS") == '-NoProfile -ExecutionPolicy Bypass -File "%s" -Vlc "%s"' % (
    os.path.join(AD2, "vlc", "mvmix", "mvmix_launch.ps1"), stub_exe), "5: ярлык создан на сценарий с подставным VLC", props.get("ARGS"))
env = dict(os.environ)
for k in ("VLC_DATA_PATH", "MV_STUB_REAL", "MV_STUB_INTF"):
    env.pop(k, None)
for n in ("stub_out.txt", "stub_done.txt"):
    f = os.path.join(stub_dir, n)
    if os.path.exists(f): os.remove(f)
subprocess.run(props.get("TARGET", "") + " " + props.get("ARGS", ""), env=env, stdin=subprocess.DEVNULL, timeout=120,
               creationflags=0x08000000)          # CREATE_NO_WINDOW: окно сценария не показывать
done = os.path.join(stub_dir, "stub_done.txt")
for _ in range(60):                               # сценарий не ждёт VLC: подставной заканчивает сам
    if os.path.exists(done): break
    time.sleep(0.25)
vals = vlciso.stub_values(stub_dir)
rep(os.path.exists(done) and vals.get("VLC_DATA_PATH") == os.path.join(AD2, "vlc", "mvmix", "data"),
    "5: команда ярлыка открывает VLC с каталогом данных MV Mix", vals or "подставной VLC не запускался")
rep(vals.get("ARGS") == "--qt-continue=0|--extraintf|luaintf{intf=mvmix}", "5: ... и с параметрами MV Mix", vals.get("ARGS"))
shutil.rmtree(os.path.join(T, "stub_tmp"), ignore_errors=True)

# --- 6) тихое удаление: остаток автозапуска старой версии в vlcrc и файлы прежней
# версии в папках VLC тоже убираются
write(vlcrc, ["[qt]", "my-own-setting=42", "# --- MV Mix begin ---", "extraintf=luaintf", "lua-intf=mvmix", "qt-continue=0",
              "# --- MV Mix end ---", ""])
open(os.path.join(vlcdir, "mvmix.log"), "wb").write(b"\xef\xbb\xbf2026-12-05 13:00:00 [INFO] test\r\n")
os.makedirs(os.path.join(vlcdir, "lua", "intf"), exist_ok=True); os.makedirs(os.path.join(vlcdir, "lua", "extensions"), exist_ok=True)
open(os.path.join(vlcdir, "lua", "intf", "mvmix.lua"), "w").write("x")
open(os.path.join(vlcdir, "lua", "extensions", "mvmix_ui.lua"), "w").write("x")
rc, out = ps("uninstall.ps1", "-Silent", "-AppData", AD, "-Desktop", DESK)
rep(rc == 0 and "Готово" in out, "6: тихое удаление завершилось", out[-160:])
rep(not any(os.path.exists(f) for f in files.values()) and not os.path.exists(os.path.join(vlcdir, "mvmix")), "6: файлы плагина удалены (движок, окно, сценарий, инструменты)")
rep(not any(os.path.exists(os.path.join(vlcdir, rel)) for rel in LEGACY), "6: файлы прежней версии из папок VLC удалены")
rep(not os.path.exists(os.path.join(vlcdir, "mvmix.log")), "6: журнал mvmix.log удалён")
rep(not os.path.exists(lnk), "6: ярлык удалён")
rep(not active(vlcrc, "extraintf") and not active(vlcrc, "lua-intf") and active(vlcrc, "my-own-setting") == ["42"]
    and "MV Mix" not in open(vlcrc, encoding="utf-8").read(),
    "6: остаток автозапуска MV Mix убран из vlcrc, прочие настройки целы", "%s / %s" % (active(vlcrc, "extraintf"), active(vlcrc, "my-own-setting")))
rep(os.path.exists(vlcrc), "6: vlcrc на месте")

# --- 7) окно удаления за пределами экрана (после повторной установки)
rc, out = ps("install.ps1", "-Silent", *common)
rep7 = os.path.join(ROOT, "selftest_uninstall.txt")
rc, out = ps("uninstall.ps1", "-SelfTest", "-ReportFile", rep7, *common)
lines = dict(l.split("=", 1) for l in open(rep7, encoding="utf-8").read().splitlines() if "=" in l)
rep(rc == 0 and lines.get("result") == "0" and lines.get("progress") == "100" and lines.get("go_text") == "Удалено", "7: окно удаления: выполнено, окно не закрывалось само", str(lines))
rep(not os.path.exists(files["движок"]) and not os.path.exists(lnk), "7: окно удаления: файлы и ярлык удалены")

shutil.rmtree(ROOT, ignore_errors=True)
print("\n== " + ("УСТАНОВЩИК/УДАЛЕНИЕ: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
