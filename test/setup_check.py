# -*- coding: utf-8 -*-
# setup_check.py — проверка mvmix_setup.ps1 (чистка vlcrc) на КОПИЯХ файла.
# Реальный %APPDATA%\vlc не трогается: скрипту подсовывается другой APPDATA.
# Установщик в vlcrc ничего не пишет — плейлист запускается ярлыком «MV Mix»,
# а настройки сеанса применяет движок. Скрипт только забирает то, что
# оставили в vlcrc прежние версии установщика. Случаи:
#   1) установка поверх старой версии: автозапуск и ключи убраны, прежние
#      значения возвращены из резервной копии;
#   2) чистый vlcrc (в том числе со своими значениями тех же ключей)
#      не переписывается вообще;
#   3) повторная установка ничего не меняет;
#   4) новый VLC переписал vlcrc без маркеров;
#   5) свои интерфейс и Lua-скрипт пользователя;
#   6) luaintf пользователя с другим скриптом;
#   7) vlcrc нет (и осталась одна резервная копия);
#   8) без резервной копии: убраны только наши ключи;
#   9) режим Uninstall делает то же самое;
#  10) байтовая точность: BOM, не-ASCII путь, переводы строк;
#  11) строка lua-intf=mvmix без маркеров и без luaintf.
# usage: python -I setup_check.py
import os, shutil, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(T, "setup_tmp")
SCRIPT = os.path.join(os.path.dirname(T), "mvmix_setup.ps1")
SAMPLE = os.path.join(os.environ["APPDATA"], "vlc", "vlcrc.mvmix-orig")   # vlcrc до установки MV Mix
# если образца на этой машине нет — похожий файл своими строками
SYNTHETIC = "\n".join([
    "###", "###  vlc 3.0.24 Vetinari", "###", "",
    "[qt]", "#qt-privacy-ask=1", "#qt-recentplay-filter=0", "#extraintf=", "#lua-intf=", "#lua-config=", "",
    "[audio]", "#audio-replay-gain-mode=none", "#audio-replay-gain-default=-5", "volume=256", "",
    "[core]", "#video-title-show=1", "#video-title-timeout=3000", "#file-logging=0", ""])
KEYS = ("extraintf", "lua-intf", "video-title-show", "qt-video-autoresize", "qt-continue",
        "audio-replay-gain-mode", "audio-replay-gain-default", "audio-replay-gain-preamp", "audio-replay-gain-peak-protection")
# блок, который прежние версии установщика дописывали в конец vlcrc
BLOCK = ["# --- MV Mix begin ---", "extraintf={extr}", "lua-intf={lua}",
         "video-title-show=0", "qt-video-autoresize=0", "qt-continue=0", "audio-replay-gain-mode=album",
         "audio-replay-gain-default=-5", "audio-replay-gain-preamp=0", "audio-replay-gain-peak-protection=1",
         "# --- MV Mix end ---"]
results = []
def rep(ok, text, extra=""):
    results.append(ok); print(("  OK   " if ok else "  FAIL ") + text + (("  [%s]" % extra) if extra else ""), flush=True)
def run(mode, appdata):
    env = dict(os.environ, APPDATA=appdata)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, "-Mode", mode],
                       capture_output=True, env=env, stdin=subprocess.DEVNULL, timeout=60)
    out = r.stdout.decode("utf-8", "replace").strip()
    assert r.returncode == 0, (mode, r.returncode, out, r.stderr.decode("utf-8", "replace"))
    return out
def active(lines, key):
    return [l.split("=", 1)[1].strip() for l in lines if l.startswith(key + "=")]
def ours(lines):
    """наш автозапуск в активных строках файла"""
    return any("mvmix" in v for v in active(lines, "extraintf")) or active(lines, "lua-intf") == ["mvmix"]
def key_lines(lines):
    return [l for l in lines if any(l.startswith(k + "=") for k in KEYS)]
def others(lines):
    return [l for l in lines if not any(l.startswith(k + "=") for k in KEYS)
            and l not in ("# --- MV Mix begin ---", "# --- MV Mix end ---")]
def old_install(orig, extr, lua, newline):
    """vlcrc таким, каким его оставлял установщик прежних версий: строки с
    нашими ключами вынесены в блок в конце файла"""
    body = [l for l in orig if not any(l.startswith(k + "=") for k in KEYS)]
    return (newline.join(body + [l.format(extr=extr, lua=lua) for l in BLOCK]) + newline).encode("utf-8")
def old_block(extr, lua, newline):
    return (newline.join(BLOCK) + newline).format(extr=extr, lua=lua).encode("utf-8")

shutil.rmtree(ROOT, ignore_errors=True)
def fresh(name, data=None, backup=None):
    appdata = os.path.join(ROOT, name)
    os.makedirs(os.path.join(appdata, "vlc"))
    if data is not None:
        open(os.path.join(appdata, "vlc", "vlcrc"), "wb").write(data)
    if backup is not None:
        open(os.path.join(appdata, "vlc", "vlcrc.mvmix-orig"), "wb").write(backup)
    return appdata
def rb(appdata):
    p = os.path.join(appdata, "vlc", "vlcrc")
    return open(p, "rb").read() if os.path.exists(p) else None
def rd(appdata):
    return (rb(appdata) or b"").decode("utf-8").splitlines()
def bk(appdata):
    return os.path.exists(os.path.join(appdata, "vlc", "vlcrc.mvmix-orig"))

sample = open(SAMPLE, "rb").read() if os.path.exists(SAMPLE) else SYNTHETIC.encode("utf-8")
orig = sample.decode("utf-8", "replace").splitlines()
print("образец: vlcrc пользователя до установки — %d строк (%s); исходные значения:" % (
    len(orig), "настоящий" if os.path.exists(SAMPLE) else "составленный"),
    {k: active(orig, k) for k in ("extraintf", "lua-intf", "qt-continue", "audio-replay-gain-mode")})

# 1) установка поверх старой версии: автозапуск убран, прежние значения возвращены
a = fresh("upgrade", old_install(orig, "luaintf", "mvmix", "\n"), sample)
o1 = run("Install", a)
l1 = rd(a)
rep(not ours(l1) and "MV Mix" not in "\n".join(l1), "1: автозапуск и блок MV Mix убраны из vlcrc", str(key_lines(l1)))
rep(sorted(l1) == sorted(orig), "1: vlcrc равен тому, что был до установки MV Mix (как множество строк)",
    "%d/%d" % (len(l1), len(orig)))
rep(others(l1) == others(orig), "1: прочие строки в прежнем порядке")
rep(rb(a).endswith(b"\n") == sample.endswith(b"\n"), "1: перевод строки в конце сохранён")
rep("autostart removed" in o1, "1: сообщение об очистке", o1)
rep(not bk(a), "1: резервная копия удалена")

# 2) чистый vlcrc установщик не переписывает
b = fresh("clean", sample)
t0 = os.path.getmtime(os.path.join(b, "vlc", "vlcrc"))
time.sleep(0.05)
o2 = run("Install", b)
rep("not touched" in o2, "2: чистый vlcrc — сообщение «не тронут»", o2)
rep(rb(b) == sample and os.path.getmtime(os.path.join(b, "vlc", "vlcrc")) == t0, "2: чистый vlcrc не переписан ни байтом (и не сохранён заново)")
rep(not bk(b), "2: резервная копия не появляется")
own = orig + ["qt-continue=0", "audio-replay-gain-mode=track", "video-title-show=0"]
b2 = fresh("own", ("\n".join(own) + "\n").encode("utf-8"))
o2b = run("Install", b2)
rep("not touched" in o2b and sorted(rd(b2)) == sorted(own) and key_lines(rd(b2)) == key_lines(own),
    "2: свои значения тех же ключей — на месте", str(key_lines(rd(b2))))

# 3) повторная установка ничего не меняет
before = rb(a)
o3 = run("Install", a)
rep(rb(a) == before and "not touched" in o3, "3: повторная установка ничего не меняет", o3)

# 4) новый VLC переписал vlcrc по-своему: маркеров нет, ключи остались где-то в середине
cut = max(1, len(orig) // 2)
rewritten = orig[:cut] + [l.format(extr="luaintf", lua="mvmix") for l in BLOCK[1:-1]] + orig[cut:]
c = fresh("rewritten", ("\n".join(rewritten) + "\n").encode("utf-8"), sample)
run("Install", c)
l4 = rd(c)
rep(not ours(l4) and sorted(l4) == sorted(orig) and others(l4) == others(orig), "4: переписанный без маркеров vlcrc очищен и возвращён к исходному",
    str(key_lines(l4)))

# 5) у пользователя свои интерфейс и Lua-скрипт
custom = ["[qt]", "extraintf=rc", "lua-intf=other", "qt-continue=1", "", "[audio]", "al volume=1.5"]
cdata = ("\n".join(custom) + "\n").encode("utf-8")
d = fresh("custom", old_install(custom, "rc:luaintf{intf=mvmix}", "other", "\n"), cdata)
run("Install", d)
l5 = rd(d)
rep(active(l5, "extraintf") == ["rc"] and active(l5, "lua-intf") == ["other"] and active(l5, "qt-continue") == ["1"],
    "5: наш движок убран, интерфейс rc, скрипт и настройка пользователя возвращены",
    "%s / %s / %s" % (active(l5, "extraintf"), active(l5, "lua-intf"), active(l5, "qt-continue")))
rep("al volume=1.5" in l5 and "[qt]" in l5 and sorted(l5) == sorted(custom), "5: прочие настройки не тронуты")

# 6) у пользователя luaintf с другим скриптом
two = ["extraintf=luaintf", "lua-intf=other"]
e = fresh("lua_other", old_install(two, "luaintf:luaintf{intf=mvmix}", "other", "\n"), ("\n".join(two) + "\n").encode("utf-8"))
run("Install", e)
l6 = rd(e)
rep(active(l6, "extraintf") == ["luaintf"] and active(l6, "lua-intf") == ["other"] and l6 == two,
    "6: второй Lua-скрипт не задет, vlcrc равен исходному", str(l6))

# 7) vlcrc ещё нет (VLC ни разу не сохранял настройки)
f = fresh("nofile")
o7 = run("Install", f)
rep("nothing to do" in o7 and rb(f) is None, "7: без vlcrc — ничего не делает и файла не создаёт", o7)
f2 = fresh("nofile_backup", None, sample)
o7b = run("Uninstall", f2)
rep(rb(f2) is None and not bk(f2), "7: без vlcrc устаревшая резервная копия убрана, файл не создан", o7b)

# 8) без резервной копии: убраны только наши ключи, прежние значения
#    остальных неизвестны — действуют умолчания VLC
base8 = ["extraintf=rc", "qt-continue=1", "", "volume=2"]
g = fresh("nobackup", old_install(base8, "rc:luaintf", "mvmix", "\n"))
run("Install", g)
l8 = rd(g)
rep(active(l8, "extraintf") == ["rc"] and "volume=2" in l8 and not ours(l8) and active(l8, "qt-continue") in ([], ["1"])
    and not any("MV Mix" in l for l in l8), "8: без резервной копии убраны только наши ключи", str(l8))

# 9) режим Uninstall делает то же: чистит старое, чистое не трогает
h = fresh("uninst_old", old_install(orig, "luaintf", "mvmix", "\n"), sample)
run("Uninstall", h)
rep(not ours(rd(h)) and sorted(rd(h)) == sorted(orig) and not bk(h), "9: Uninstall убирает автозапуск старой версии")
i = fresh("uninst_clean", sample)
o9b = run("Uninstall", i)
rep("not touched" in o9b and rb(i) == sample, "9: Uninstall чистый vlcrc не трогает", o9b)

# 10) байтовая точность: BOM, не-ASCII путь в UTF-8, CRLF и LF
path = "file-logging-path=C:\\\u041a\u043b\u0438\u043f\u044b\\vlc.log"          # C:\Клипы\vlc.log
for tag, nl in (("CRLF", b"\r\n"), ("LF", b"\n")):
    head = b"\xef\xbb\xbf[qt]" + nl + path.encode("utf-8") + nl + b"qt-continue=1" + nl
    j = fresh("bytes_" + tag, head + old_block("luaintf", "mvmix", nl.decode()), head)
    run("Install", j)
    want = b"\xef\xbb\xbf[qt]" + nl + path.encode("utf-8") + nl + b"qt-continue=1" + nl
    rep(rb(j) == want, "10 (%s): BOM, не-ASCII путь и переводы строк сохранены побайтно" % tag, repr(rb(j)))

# 11) осталась только строка lua-intf=mvmix (без маркеров и без luaintf)
k = fresh("lua_only", b"[qt]\nqt-continue=0\nlua-intf=mvmix\n", b"[qt]\nqt-continue=0\n")
run("Install", k)
l11 = rd(k)
rep(l11 == ["[qt]", "qt-continue=0"], "11: одинокая строка lua-intf=mvmix убрана, прочее на месте", str(l11))

shutil.rmtree(ROOT, ignore_errors=True)
print("\n== " + ("НАСТРОЙКИ VLC (mvmix_setup.ps1): ВСЁ ПРОЙДЕНО" if all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
