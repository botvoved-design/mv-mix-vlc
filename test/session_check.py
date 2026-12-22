# -*- coding: utf-8 -*-
# session_check.py — настройки сеанса MV Mix не попадают в конфигурацию VLC.
# Движок задаёт экран и звук временными переменными VLC (libvlc + звуковой
# выход), а vlcrc не трогает: иначе кнопка «Сохранить» в настройках VLC во
# время сеанса записала бы наши значения в vlcrc. Проверка — два сеанса VLC
# без окна и звука с тестовой копией движка (test\vlciso.py):
#   1) сеанс с движком: в конфигурации (то, что «Сохранить» пишет в vlcrc)
#      значения те же, что без движка; в переменных libvlc — наши;
#   2) движения настроек, которые пользователь выключил, нет;
#   3) целочисленная qt-continue приходит из командной строки (так делает
#      сценарий ярлыка), вещественной «подделки» не возникает.
# Реальный профиль не пишется: процессы снимаются по PID.
# usage: python -I session_check.py
import os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlciso
sys.stdout.reconfigure(encoding="utf-8")

T = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(T, "e2e_session")          # путь латиницей: VLC_DATA_PATH кириллицу не читает
KEYS = ["qt-continue", "video-title-show", "video-title-timeout", "qt-video-autoresize",
        "audio-replay-gain-mode", "audio-replay-gain-default", "audio-replay-gain-preamp",
        "audio-replay-gain-peak-protection", "gain"]

PROBE = r'''
-- наборщик: через 3 с печатает в журнал VLC конфигурацию и переменные сеанса
local function say(s) vlc.msg.info("[mvmix_probe] " .. tostring(s)) end
local lib = vlc.object.libvlc()
vlc.misc.mwait(vlc.misc.mdate() + 3000000)
for _, k in ipairs({%(keys)s}) do
    local ok, v = pcall(vlc.config.get, k)
    say("cfg " .. k .. "=" .. (ok and tostring(v) or "nil"))
    local _, lv = pcall(vlc.var.get, lib, k)
    say("var " .. k .. "=" .. tostring(lv))
    local _, iv = pcall(vlc.var.inherit, lib, k)
    say("inh " .. k .. "=" .. tostring(iv))
end
local ok_a, aout = pcall(vlc.object.aout)
local _, am = pcall(vlc.var.get, ok_a and aout or nil, "audio-replay-gain-mode")
say("aout=" .. tostring(ok_a and aout ~= nil) .. " mode=" .. tostring(am))
-- прокачать буфер файлового журнала (4 КБ): иначе хвост теряется при снятии
for i = 1, 400 do vlc.msg.dbg("[mvmix_probe] flush " .. i) end
vlc.misc.mwait(vlc.misc.mdate() + 30000000)
''' % {"keys": ", ".join('"%s"' % k for k in KEYS)}

results = []
def rep(ok, text, extra=""):
    results.append(ok); print(("  OK   " if ok else "  FAIL ") + text + (("  [%s]" % extra) if extra else ""), flush=True)

def session(name, tag, with_engine, cfg_lines):
    shutil.rmtree(ROOT, ignore_errors=True)
    prof = vlciso.make_profile(ROOT, tag)
    # пустая папка с клипами: движок применяет настройки сеанса при старте
    # и ждёт, ничего не играя и не размечая
    empty = os.path.join(prof["prof"], "empty")
    os.makedirs(empty)
    prof["put_cfg"](["folder=" + empty] + cfg_lines)
    with open(os.path.join(prof["intf"], "mvmix_probe.lua"), "w", encoding="utf-8") as f:
        f.write(PROBE)
    log = os.path.join(ROOT, "vlc.log")
    if os.path.exists(log): os.remove(log)
    intfs = "luaintf{intf=mvmix_probe}"
    if with_engine: intfs = "luaintf{intf=%s}:" % vlciso.ENGINE_INTF + intfs
    p = vlciso.launch(["-I", "dummy", "--no-video", "--aout=dummy", "--no-loop", "--extraintf", intfs,
                       "--verbose=2", "--file-logging", "--logfile=" + log], prof["env"])
    time.sleep(7)
    alive = p.poll() is None
    if alive: p.kill()
    p.wait()
    txt = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
    print("       (сеанс «%s»: журнал %d байт, VLC %s)" % (name, len(txt), "снят опросом" if alive else "закрылся сам"), flush=True)
    if "[mvmix_probe]" not in txt:
        for line in txt.splitlines()[:12]: print("         | " + line[:150])
    vals, kind = {}, {}
    for line in txt.splitlines():
        if "[mvmix_probe] " in line and "flush" not in line:
            body = line.split("[mvmix_probe] ", 1)[1]
            for prefix in ("cfg", "var", "inh"):
                if body.startswith(prefix + " "):
                    k, v = body[len(prefix) + 1:].split("=", 1)
                    vals[(prefix, k)] = v
            if body.startswith("aout="):
                kind["aout"] = body[5:]
    return vals, kind, txt, alive

def fmt(v):
    return v if v is not None else "nil"

def eq(got, want):
    """сравнение напечатанных значений: числа — как числа (tostring(-5.0) даёт «-5» или «-5.0»)"""
    a, b = tonumber(got), tonumber(want)
    return (a is not None and b is not None and abs(a - b) < 1e-9) or got == want

def tonumber(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None

def bad_vals(vals, want, prefix):
    return ["%s=%s" % (k, vals.get((prefix, k))) for k, v in want.items() if not eq(vals.get((prefix, k)), v)]

def same_cfg(a, b):
    return all(a.get(("cfg", k)) == b.get(("cfg", k)) and a.get(("cfg", k)) is not None for k in KEYS)

def no_lua_errors(txt):
    return "VLC lua error" not in txt and "variables.c" not in txt

# --- 1) движок с настройками по умолчанию (скрывать название, окно одного размера)
on, kind_on, txt_on, alive_on = session("default", "on", True, ["hide_track_title=yes", "fixed_video_window=yes"])
# --- 2) обе экранные настройки выключены
off, kind_off, txt_off, alive_off = session("off", "off", True, ["hide_track_title=no", "fixed_video_window=no"])
# --- 3) контроль: тот же запуск без движка
ctl, kind_ctl, txt_ctl, alive_ctl = session("ctl", "ctl", False, [])

rep(alive_on and alive_off and alive_ctl, "все три сеанса VLC дожили до опроса (движок не уронил VLC)")
rep("MV Mix 1.0.2 запущен" in txt_on and "MV Mix 1.0.2 запущен" in txt_off, "движок в обоих сеансах запущен")
for name, vals, txt in (("умолчания", on, txt_on), ("выключено", off, txt_off), ("контроль", ctl, txt_ctl)):
    rep(all((("cfg", k) in vals) for k in KEYS), "сеанс «%s»: наборщик напечатал все значения" % name)
    rep(no_lua_errors(txt), "сеанс «%s»: в журнале нет ошибок Lua" % name, [l for l in txt.splitlines() if "VLC lua error" in l][:1])

diff = [k for k in KEYS if on.get(("cfg", k)) != ctl.get(("cfg", k))]
rep(not diff, "1: с движком конфигурация VLC (то, что «Сохранить» пишет в vlcrc) не отличается от запуска без движка", diff)
diff = [k for k in KEYS if off.get(("cfg", k)) != ctl.get(("cfg", k))]
rep(not diff, "2: то же с выключенными экранными настройками", diff)

WANT = {"qt-continue": "0", "video-title-show": "false", "qt-video-autoresize": "false",
        "audio-replay-gain-mode": "album", "audio-replay-gain-default": "-5", "audio-replay-gain-preamp": "0",
        "audio-replay-gain-peak-protection": "true", "gain": "1"}
bad = bad_vals(on, WANT, "var")
rep(not bad, "1: в переменных libvlc — настройки сеанса MV Mix", bad)
rep(on.get(("var", "video-title-timeout")) == "nil", "1: video-title-timeout движок не трогает (надпись выключена опцией video-title-show)", on.get(("var", "video-title-timeout")))
bad = bad_vals(on, WANT, "inh")
rep(not bad, "1: наследники (видеоокно, звуковой выход) прочитают те же значения", bad)
rep(on.get(("inh", "video-title-timeout")) == ctl.get(("inh", "video-title-timeout")), "1: video-title-timeout наследуется как у обычного VLC — целым типом", "%s / %s" % (on.get(("inh", "video-title-timeout")), ctl.get(("inh", "video-title-timeout"))))
a = kind_on.get("aout", "")
rep(a.startswith("true ") and "mode=album" in a, "1: копия режима ReplayGain на звуковом выходе тоже переключена", a)
bad = ["%s=%s" % (k, off.get(("var", k))) for k in ("video-title-show", "qt-video-autoresize") if off.get(("var", k)) != "nil"]
rep(not bad, "2: выключенные настройки движок не создаёт", bad)
rep(off.get(("var", "audio-replay-gain-mode")) == "album", "2: громкость выравнивается независимо от экранных настроек")
bad = ["%s=%s" % (k, ctl.get(("var", k))) for k in KEYS if k != "qt-continue" and ctl.get(("var", k)) != "nil"]
rep(not bad and ctl.get(("var", "qt-continue")) == "0", "3: контроль: без движка переменных нет, кроме qt-continue из командной строки", bad)
rep("not found" not in txt_on and "not found" not in txt_off, "движок не задаёт значения в несуществующие переменные (в журнале нет предупреждений «not found»)",
    [l for l in (txt_on + txt_off).splitlines() if "not found" in l][:2])

for k in KEYS:
    print("       %-32s cfg: %-10s var: %-8s (без движка: var %s)" % (k, on.get(("cfg", k)), on.get(("var", k)), ctl.get(("var", k))))
shutil.rmtree(ROOT, ignore_errors=True)
print("\n== " + ("НАСТРОЙКИ СЕАНСА: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
