# -*- coding: utf-8 -*-
# setup_check.py — проверка mvmix_setup.ps1 (правка vlcrc) на КОПИЯХ файла.
# Реальный %APPDATA%\vlc не трогается: скрипту подсовывается другой APPDATA.
# Случаи: установка поверх настоящего vlcrc, повторная установка (то же
# самое), vlcrc переписан новым VLC (без маркеров), удаление с возвратом
# прежних значений, чужие интерфейсы и Lua-скрипты пользователя, отсутствие
# vlcrc, удаление без резервной копии.
# usage: python -I setup_check.py
import os, shutil, subprocess, sys
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(T, "setup_tmp")
SCRIPT = os.path.join(os.path.dirname(T), "mvmix_setup.ps1")
SAMPLE = os.path.join(os.environ["APPDATA"], "vlc", "vlcrc.mvmix-orig")   # vlcrc до установки MV Mix
KEYS = ("extraintf", "lua-intf", "video-title-show", "qt-video-autoresize", "qt-continue",
        "audio-replay-gain-mode", "audio-replay-gain-default", "audio-replay-gain-preamp", "audio-replay-gain-peak-protection")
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
    vals = [l.split("=", 1)[1].strip() for l in lines if l.lstrip().startswith(key + "=") and not l.lstrip().startswith("#")]
    return vals
def strip_ours(lines):
    out, block = [], False
    for l in lines:
        if l == "# --- MV Mix begin ---": block = True; continue
        if l == "# --- MV Mix end ---": block = False; continue
        if block: continue
        if any(l.lstrip().startswith(k + "=") for k in KEYS): continue
        out.append(l)
    return out

shutil.rmtree(ROOT, ignore_errors=True)
def fresh(name, text=None):
    appdata = os.path.join(ROOT, name)
    os.makedirs(os.path.join(appdata, "vlc"))
    if text is not None:
        open(os.path.join(appdata, "vlc", "vlcrc"), "w", encoding="utf-8", newline="").write(text)
    return appdata
def rd(appdata):
    return open(os.path.join(appdata, "vlc", "vlcrc"), encoding="utf-8").read().splitlines()

sample = open(SAMPLE, encoding="utf-8", errors="replace").read()
print("образец: vlcrc пользователя до установки — %d строк; исходные значения:" % len(sample.splitlines()),
      {k: active(sample.splitlines(), k) for k in ("extraintf", "lua-intf", "qt-continue", "audio-replay-gain-mode")})

# 1) установка поверх настоящего vlcrc
a = fresh("real", sample)
run("Install", a)
lines = rd(a)
rep(len(active(lines, "extraintf")) == 1 and "luaintf" in active(lines, "extraintf")[0], "1: extraintf содержит luaintf", str(active(lines, "extraintf")))
rep(active(lines, "lua-intf") == ["mvmix"], "1: lua-intf=mvmix")
rep(all(len(active(lines, k)) == 1 for k in KEYS[2:]), "1: остальные ключи заданы по одному разу")
rep(lines.count("# --- MV Mix begin ---") == 1 and lines.count("# --- MV Mix end ---") == 1, "1: блок маркеров на месте")
orig_strip = strip_ours(sample.splitlines())
rep(strip_ours(lines) == orig_strip, "1: все прочие строки vlcrc сохранены в прежнем порядке", "%d/%d" % (len(strip_ours(lines)), len(orig_strip)))
backup = os.path.join(a, "vlc", "vlcrc.mvmix-orig")
rep(os.path.exists(backup) and open(backup, encoding="utf-8", errors="replace").read() == sample, "1: резервная копия равна исходному файлу")

# 2) повторная установка — тот же результат
before = rd(a)
out2 = run("Install", a)
rep(rd(a) == before, "2: повторная установка ничего не меняет", out2)
rep(open(backup, encoding="utf-8", errors="replace").read() == sample, "2: резервная копия не перезаписана")

# 3) новый VLC переписал vlcrc по-своему: маркеров нет, ключи остались
rewritten = strip_ours(before) + [l for l in before if any(l.lstrip().startswith(k + "=") for k in KEYS)]
open(os.path.join(a, "vlc", "vlcrc"), "w", encoding="utf-8", newline="").write("\r\n".join(rewritten) + "\r\n")
run("Install", a)
lines3 = rd(a)
rep(all(len(active(lines3, k)) == 1 for k in KEYS), "3: после переписанного VLC каждый ключ задан один раз")
rep(strip_ours(lines3) == orig_strip, "3: прочие строки по-прежнему на месте")

# 4) удаление: прежние значения возвращены
run("Uninstall", a)
lines4 = rd(a)
orig_lines = sample.splitlines()
rep(sorted(strip_ours(lines4) + [l for l in lines4 if any(l.lstrip().startswith(k + "=") for k in KEYS)]) == sorted(orig_lines),
    "4: после удаления vlcrc равен исходному (как множество строк)", "%d/%d" % (len(lines4), len(orig_lines)))
rep(not os.path.exists(backup), "4: резервная копия удалена")

# 5) у пользователя свои интерфейс и Lua-скрипт
custom = "[qt]\nextraintf=rc\nlua-intf=other\nqt-continue=1\n\n[audio]\nal volume=1.5\n"
b = fresh("custom", custom)
run("Install", b)
l5 = rd(b)
rep(active(l5, "extraintf") == ["rc:luaintf{intf=mvmix}"] and active(l5, "lua-intf") == ["other"], "5: наш движок добавлен РЯДОМ с интерфейсом rc и чужим скриптом",
    "%s / %s" % (active(l5, "extraintf"), active(l5, "lua-intf")))
rep("al volume=1.5" in l5 and "[qt]" in l5, "5: прочие настройки не тронуты")
run("Uninstall", b)
l5u = rd(b)
rep(active(l5u, "extraintf") == ["rc"] and active(l5u, "lua-intf") == ["other"] and active(l5u, "qt-continue") == ["1"],
    "5: при удалении своё убрано, настройки пользователя возвращены", "%s / %s" % (active(l5u, "extraintf"), active(l5u, "lua-intf")))

# 6) у пользователя luaintf с другим скриптом
c = fresh("lua_other", "extraintf=luaintf\nlua-intf=other\n")
run("Install", c)
l6 = rd(c)
rep(active(l6, "extraintf") == ["luaintf:luaintf{intf=mvmix}"] and active(l6, "lua-intf") == ["other"], "6: второй Lua-скрипт не заменяет первый", str(active(l6, "extraintf")))
run("Uninstall", c)
l6u = rd(c)
rep(active(l6u, "extraintf") == ["luaintf"] and active(l6u, "lua-intf") == ["other"], "6: удаление возвращает исходные две строки")

# 7) vlcrc ещё нет (VLC ни разу не сохранял настройки)
d = fresh("nofile")
o7 = run("Install", d)
l7 = rd(d)
rep(active(l7, "extraintf") == ["luaintf"] and active(l7, "lua-intf") == ["mvmix"] and len(l7) == 11, "7: vlcrc создан с ключами MV Mix", o7)
run("Uninstall", d)
rep(len(rd(d)) == 0, "7: удаление оставляет пустой файл (ключей нет)", str(rd(d)))
d2 = fresh("nofile2")
o7u = run("Uninstall", d2)
rep("nothing" in o7u and not os.path.exists(os.path.join(d2, "vlc", "vlcrc")), "7: удаление, когда vlcrc нет, — ничего не делает и файла не создаёт", o7u)

# 8) удаление без резервной копии: свои ключи убраны, прочее на месте;
#    прежние значения остальных ключей неизвестны -> действуют умолчания VLC
e = fresh("nobackup", "extraintf=rc\nqt-continue=1\n\nvolume=2\n")
run("Install", e)
os.remove(os.path.join(e, "vlc", "vlcrc.mvmix-orig"))
run("Uninstall", e)
l8 = rd(e)
rep(active(l8, "extraintf") == ["rc"] and active(l8, "qt-continue") in ([], ["1"]) and "volume=2" in l8
    and not active(l8, "lua-intf") and not any("MV Mix" in l for l in l8),
    "8: без резервной копии удалены только наши ключи", str(l8))

shutil.rmtree(ROOT, ignore_errors=True)
print("\n== " + ("НАСТРОЙКИ VLC (mvmix_setup.ps1): ВСЁ ПРОЙДЕНО" if all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
