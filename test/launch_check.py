# -*- coding: utf-8 -*-
# launch_check.py — сценарий ярлыка mvmix_launch.ps1: VLC открывается с каталогом
# данных MV Mix (переменная окружения VLC_DATA_PATH) и параметром --qt-continue=0.
#   1) путь латиницей: VLC получает путь к mvmix\data и аргументы запуска;
#   2) кириллица в пути (папка пользователя «Иван Петров»): VLC читает
#      переменную в 8-битной кодировке и кириллицу не понимает — сценарий
#      подставляет ссылку-«junction» в папке Public (латиницей); повторный
#      запуск пользуется той же ссылкой, пустую папку с таким именем заменяет;
#      в настоящей папке Public ссылка тоже создаётся (и сразу убирается);
#   3) ошибки: нет VLC, нет файлов MV Mix, негде создать ссылку — код 1,
#      текст, VLC не запускается;
#   4) вся цепочка с настоящим VLC (без окна и звука): сценарий → VLC сам
#      находит скрипт в каталоге данных, в том числе через ссылку;
#   5) удаление (uninstall.ps1) убирает и ссылку.
# Подставной vlc.exe (vlciso.build_stub) записывает окружение и аргументы;
# «движок» в каталоге данных — заглушка, реальный профиль VLC не пишется
# (настоящий VLC запускается без интерфейса и снимается по PID).
# Комплект — MV_TEST_KIT (черновой: mk_kit_tmp.py), иначе MV-Mix-1.0.2.
# usage: python -I launch_check.py
import os, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlciso
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
K = vlciso.kit_dir()
ROOT = os.path.join(T, "e2e_launch")
LAUNCHER = os.path.join(K, "mvmix_launch.ps1")
STUB = os.path.join(vlciso.build_stub("launch"), "vlc.exe")
STUB_DIR = os.path.dirname(STUB)
WANT_ARGS = "--qt-continue=0|--extraintf|luaintf{intf=mvmix}"
# имя скрипта для цепочки с настоящим VLC. НЕ mvmix: VLC ищет скрипты сначала
# в lua\intf профиля, и с именем mvmix загрузился бы реально установленный
# движок, который размечает настоящие клипы
STUB_INTF = "mvmix_launchcheck"
# заглушка движка: печатает в журнал VLC то, что увидит настоящий движок
STUB_ENGINE = r'''
local function say(s) vlc.msg.info("[mvmix_stub] " .. tostring(s)) end
local lib = vlc.object.libvlc()
say("datadir=" .. tostring(select(2, pcall(vlc.config.datadir))))
say("qt-continue=" .. tostring(select(2, pcall(vlc.var.get, lib, "qt-continue"))))
say("extraintf=" .. tostring(select(2, pcall(vlc.var.get, lib, "extraintf"))))
for i = 1, 400 do vlc.msg.dbg("[mvmix_stub] flush " .. i) end
vlc.misc.mwait(vlc.misc.mdate() + 60000000)
'''
results = []
def rep(ok, text, extra=""):
    results.append(ok); print(("  OK   " if ok else "  FAIL ") + text + (("  [%s]" % extra) if extra else ""), flush=True)

def make_tools(base):
    """профиль <base>\\vlc\\mvmix: сценарий запуска и data с заглушкой движка"""
    tools = os.path.join(base, "vlc", "mvmix")
    data = os.path.join(tools, "data")
    os.makedirs(os.path.join(data, "lua", "intf"))
    os.makedirs(os.path.join(data, "lua", "extensions"))
    shutil.copyfile(LAUNCHER, os.path.join(tools, "mvmix_launch.ps1"))
    with open(os.path.join(data, "lua", "intf", STUB_INTF + ".lua"), "w", encoding="utf-8") as f:
        f.write(STUB_ENGINE)
    # заглушка движка с настоящим именем: её требует сценарий запуска, но
    # загружаться она никогда не должна (подставной vlc.exe не передаёт
    # аргументы сценария настоящему VLC)
    with open(os.path.join(data, "lua", "intf", "mvmix.lua"), "w", encoding="utf-8") as f:
        f.write('error("[launch_check] заглушка mvmix.lua не должна загружаться")\n')
    return tools, data

def wait_for(path, cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if os.path.exists(path) and cond(vlciso.read_text(path)):
            return True
        time.sleep(0.25)
    return os.path.exists(path) and cond(vlciso.read_text(path))

def run_launcher(tools, vlc_exe, extra_env=None, wait=True):
    """ VLC_EXE запускается сценарием; wait — ждать конца подставного vlc.exe"""
    for n in ("stub_out.txt", "stub_done.txt", "child.pid", "chain.log"):
        p = os.path.join(STUB_DIR, n)
        if os.path.exists(p): os.remove(p)
    env = dict(os.environ); env.pop("VLC_DATA_PATH", None); env.pop("MV_STUB_REAL", None)
    env.update(extra_env or {})
    rc, out = vlciso.run_ps(os.path.join(tools, "mvmix_launch.ps1"), "-Silent", "-Vlc", vlc_exe, env=env)
    done = wait_for(os.path.join(STUB_DIR, "stub_done.txt"), lambda s: s == "ok") if wait else None
    return rc, out, vlciso.stub_values(STUB_DIR), done

def same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))

def links_in(pub):
    return sorted(n for n in os.listdir(pub) if n.startswith("MV-Mix-data-")) if os.path.isdir(pub) else []

shutil.rmtree(ROOT, ignore_errors=True)
if not os.path.exists(LAUNCHER):
    print("нет сценария запуска в комплекте:", LAUNCHER, "— соберите комплект (mk_kit_tmp.py / build_release.py)")
    sys.exit(1)
rc = 0

print("== 1. путь латиницей ==")
a_base = os.path.join(ROOT, "a", "User")
a_tools, a_data = make_tools(a_base)
rc, out, vals, done = run_launcher(a_tools, STUB)
rep(rc == 0 and done, "сценарий отработал без ошибок", out[-160:])
rep(vals.get("VLC_DATA_PATH") == a_data, "VLC получает путь к каталогу данных mvmix\\data", vals.get("VLC_DATA_PATH"))
rep(vals.get("ARGS") == WANT_ARGS, "VLC получает аргументы запуска MV Mix", vals.get("ARGS"))

print("== 2. кириллица в пути (папка Public — временная) ==")
b_base = os.path.join(ROOT, "b", "Иван Петров")
b_pub = os.path.join(ROOT, "b", "public"); os.makedirs(b_pub)
b_env = {"PUBLIC": b_pub, "ProgramData": os.path.join(ROOT, "b", "pdata")}
os.makedirs(b_env["ProgramData"])
b_tools, b_data = make_tools(b_base)
rc, out, vals, done = run_launcher(b_tools, STUB, b_env)
link = vals.get("VLC_DATA_PATH") or ""
rep(rc == 0 and done, "сценарий отработал без ошибок", out[-160:])
rep(link.isascii() and link.startswith(b_pub) and os.path.basename(link).startswith("MV-Mix-data-"),
    "VLC получает путь латиницей — ссылку в папке Public", link)
rep(os.path.isdir(link) and same_path(link, b_data), "ссылка ведёт на настоящий каталог данных", "%s -> %s" % (link, os.path.realpath(link)))
rep(os.path.isfile(os.path.join(link, "lua", "intf", "mvmix.lua")), "через ссылку виден движок")
rc, out, vals2, done = run_launcher(b_tools, STUB, b_env)
rep(vals2.get("VLC_DATA_PATH") == link and links_in(b_pub) == [os.path.basename(link)],
    "повторный запуск пользуется той же ссылкой, вторая не создаётся", "%s / %s" % (vals2.get("VLC_DATA_PATH"), links_in(b_pub)))
# на месте ссылки — чужая пустая папка: сценарий заменяет её ссылкой
os.rmdir(link); os.makedirs(link)
rc, out, vals3, done = run_launcher(b_tools, STUB, b_env)
rep(rc == 0 and vals3.get("VLC_DATA_PATH") == link and same_path(link, b_data), "пустая папка с таким именем заменяется ссылкой", out[-160:])
rc, out, vals4, done = run_launcher(a_tools, STUB, {"PUBLIC": b_pub})
rep(vals4.get("VLC_DATA_PATH") == a_data and len(links_in(b_pub)) == 1, "для пути латиницей ссылка не нужна", vals4.get("VLC_DATA_PATH"))

print("== 3. ошибки ==")
bad_vlc = os.path.join(ROOT, "no_such_vlc.exe")
rc, out, vals, _ = run_launcher(a_tools, bad_vlc, wait=False)
time.sleep(1.5)
rep(rc == 1 and "Не найден VLC" in out and not vals, "нет VLC — код 1 и понятный текст, ничего не запускается", out[-160:])
shutil.rmtree(a_data)
rc, out, vals, _ = run_launcher(a_tools, STUB, wait=False)
time.sleep(1.5)
rep(rc == 1 and "Не найден файл MV Mix" in out and not vals, "нет файлов MV Mix — код 1 и текст, VLC не запускается", out[-160:])
a_tools, a_data = make_tools(a_base)      # вернуть каталог данных
os.makedirs(os.path.join(ROOT, "b", "Общие")); os.makedirs(os.path.join(ROOT, "b", "Данные"))
rc, out, vals, _ = run_launcher(b_tools, STUB, {"PUBLIC": os.path.join(ROOT, "b", "Общие"), "ProgramData": os.path.join(ROOT, "b", "Данные")}, wait=False)
time.sleep(1.5)
rep(rc == 1 and "латиницей" in out and not vals, "негде создать ссылку латиницей — код 1 и текст, VLC не запускается", out[-200:])

print("== 4. цепочка с настоящим VLC (без окна и звука) ==")
def chain(tools, data_path, extra_env, label):
    rc, out, vals, _ = run_launcher(tools, STUB, dict({"MV_STUB_REAL": vlciso.VLC, "MV_STUB_INTF": STUB_INTF}, **extra_env))
    log = os.path.join(STUB_DIR, "chain.log")
    ok = wait_for(log, lambda s: "[mvmix_stub] flush 200" in s, timeout=40)   # хвост журнала (последние ~4 КБ) теряется при снятии
    pid = vlciso.read_text(os.path.join(STUB_DIR, "child.pid")).strip()
    if pid.isdigit():
        vlciso.kill_pid(pid)
    closed = wait_for(os.path.join(STUB_DIR, "stub_done.txt"), lambda s: s == "ok", timeout=15)
    txt = vlciso.read_text(log)
    rep(ok and closed, label + ": настоящий VLC запустился, выполнил скрипт и был снят по PID",
        "" if (ok and closed) else "log=%d байт, flush=%s, closed=%s" % (len(txt), ok, closed))
    found = [l for l in txt.splitlines() if "Found lua interface script" in l]
    want = os.path.join(data_path, "lua", "intf", STUB_INTF + ".lua")
    rep(any(l.rstrip().lower().endswith(want.lower()) for l in found),
        label + ": VLC нашёл скрипт именно в каталоге данных MV Mix",
        found[:1] if not found or not found[0].rstrip().lower().endswith(want.lower()) else "")
    if found and not found[0].rstrip().lower().endswith(want.lower()):
        print("        want=" + ascii(want[-40:]) + " got=" + ascii(found[0][-40:]))
    rep(("datadir=" + data_path) in txt, label + ": каталог данных VLC совпадает с переданным",
        [l for l in txt.splitlines() if "datadir=" in l][:1])
    rep("[mvmix_stub] qt-continue=0" in txt, label + ": qt-continue=0 из командной строки — целого типа")
    rep("[mvmix_stub] extraintf=luaintf{intf=" + STUB_INTF + "}" in txt, label + ": движок подключён параметром --extraintf")
    rep("Couldn't find" not in txt and "foobar" not in txt and "launch_check" not in txt,
        label + ": в журнале VLC нет ошибок загрузки, заглушка mvmix.lua не загружалась")
chain(a_tools, a_data, {}, "латиницей")
chain(b_tools, link, b_env, "кириллица через ссылку")

print("== 5. удаление убирает ссылку ==")
desk = os.path.join(ROOT, "b", "desktop"); os.makedirs(desk)
env = dict(os.environ); env["PUBLIC"] = b_pub
rc, out = vlciso.run_ps(os.path.join(K, "uninstall.ps1"), "-Silent", "-AppData", b_base, "-Desktop", desk, env=env)
rep(rc == 0 and "Готово" in out, "тихое удаление завершилось", out[-200:])
rep(not os.path.exists(link) and not os.path.exists(b_tools), "удалены каталог данных и ссылка в папке Public", links_in(b_pub))
rep(os.path.basename(link) in out, "удаление сообщает о ссылке", out[-200:])

print("== 2b. настоящая папка Public (один запуск, ссылка сразу убирается) ==")
b_tools, b_data = make_tools(b_base)
real_link = ""
try:
    rc, out, vals, done = run_launcher(b_tools, STUB, {"ProgramData": os.path.join(ROOT, "b", "pdata")})
    real_link = vals.get("VLC_DATA_PATH") or ""
    rep(rc == 0 and real_link.isascii() and real_link.startswith(os.environ.get("PUBLIC", "\0"))
        and real_link != link and os.path.isdir(real_link) and same_path(real_link, b_data),
        "в настоящей папке Public ссылка создаётся и ведёт на каталог данных", (real_link or out[-200:]))
finally:
    if os.path.basename(real_link).startswith("MV-Mix-data-") and os.path.isdir(real_link) and same_path(real_link, b_data):
        os.rmdir(real_link)          # удалить только ссылку, не её цель
    rep(not real_link or not os.path.exists(real_link), "временная ссылка в настоящей папке Public убрана", real_link)

shutil.rmtree(ROOT, ignore_errors=True)
shutil.rmtree(os.path.join(T, "stub_tmp"), ignore_errors=True)
print("\n== " + ("СЦЕНАРИЙ ЗАПУСКА: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
