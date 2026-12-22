# -*- coding: utf-8 -*-
# run_tags_check.py — юнит-тесты тегов/переходов движка 1.0.2 + проверка
# целостности файлов и применения тегов самим VLC.
#   1) готовит КОПИИ (короткие фрагменты) в test\tagtmp2
#   2) test\check_tags.lua в headless VLC (запись/чтение тегов движком)
#   3) целостность: ffprobe + полный декод ffmpeg
#   4) VLC рендерит звук в WAV: размеченный (−3.25 дБ) против исходного
# usage: python -I run_tags_check.py
import os, re, shutil, struct, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import localcfg
W = os.path.join(T, "tagtmp2")
# тестовый скрипт — во временном каталоге данных (VLC_DATA_PATH): реальный
# профиль VLC не трогается; путь латиницей: VLC_DATA_PATH кириллицу не читает
TMPDATA = os.path.join(T, "tagscheck_tmp", "data")
INTF = os.path.join(TMPDATA, "lua", "intf")
VLC = r"C:\Program Files\VideoLAN\VLC\vlc.exe"
FFB = r"D:\ffmpeg-dl\ffmpeg-9.1-essentials_build\bin"
SRC = os.path.join(localcfg.need("clips"), localcfg.need("src_unit"))   # реальный клип-источник
DEVNULL = subprocess.DEVNULL
results = []
def rep(ok, text):
    results.append(ok)
    print(("  OK   " if ok else "  FAIL ") + text)

def run(cmd, timeout=120):
    return subprocess.run(cmd, capture_output=True, stdin=DEVNULL, timeout=timeout)

def lufs(path, skip=0.0):
    cmd = [os.path.join(FFB, "ffmpeg.exe"), "-hide_banner", "-nostats"]
    if skip: cmd += ["-ss", "%.2f" % skip]
    r = run(cmd + ["-i", path, "-vn", "-af", "loudnorm=print_format=json", "-f", "null", "-"])
    m = re.search(r'"input_i"\s*:\s*"([^"]+)"', r.stderr.decode("utf-8", "replace"))
    return float(m.group(1)) if m else float("nan")

# ---------- 1) подготовка копий ----------
shutil.rmtree(W, ignore_errors=True); os.makedirs(W)
b = os.path.join(W, "b.mp4")
r = run([os.path.join(FFB, "ffmpeg.exe"), "-y", "-hide_banner", "-loglevel", "error", "-i", SRC,
         "-c", "copy", "-t", "12", b])
assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-300:]
shutil.copyfile(b, os.path.join(W, "a.mp4"))
shutil.copyfile(b, os.path.join(W, "Клип — тест 'имя' [1].mp4"))
# c.mp4: то же, но без udta (вырезаем из moov)
data = open(b, "rb").read()
def boxes(buf, s, e):
    out, p = [], s
    while p + 8 <= e:
        size, typ = struct.unpack(">I4s", buf[p:p + 8])
        out.append((p, size, typ)); p += size
    return out
top = boxes(data, 0, len(data))
mo = next(x for x in top if x[2] == b"moov")
mp_off, mp_size = mo[0] + 8, mo[1] - 8
kids = boxes(data, mp_off, mp_off + mp_size)
ud = next((k for k in kids if k[2] == b"udta"), None)
assert ud is not None, "в тестовом файле нет udta — нечего вырезать"
payload = data[mp_off:ud[0]] + data[ud[0] + ud[1]:mp_off + mp_size]
open(os.path.join(W, "c.mp4"), "wb").write(data[:mo[0]] + struct.pack(">I4s", 8 + len(payload), b"moov") + payload)
print("подготовлено: a/b/c/кириллица — фрагменты по 12 с; udta вырезан из c.mp4")

# ---------- 2) Lua-тесты ----------
shutil.rmtree(os.path.join(T, "tagscheck_tmp"), ignore_errors=True); os.makedirs(INTF)
probe = os.path.join(INTF, "mvmix_tags.lua")
open(probe, "w", encoding="utf-8").write(open(os.path.join(T, "check_tags.lua"), encoding="utf-8").read())
res = os.path.join(T, "tags-result.txt")
if os.path.exists(res): os.remove(res)
env = dict(os.environ); env["VLC_DATA_PATH"] = TMPDATA
p = subprocess.Popen([VLC, "-I", "dummy", "--extraintf", "luaintf{intf=mvmix_tags}",
                      "--no-audio", "--no-video"], env=env, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)
for _ in range(120):
    if os.path.exists(res): break
    time.sleep(0.25)
p.kill(); p.wait(timeout=10); time.sleep(0.3)
shutil.rmtree(os.path.join(T, "tagscheck_tmp"), ignore_errors=True)
print("== Lua-тесты ==")
if os.path.exists(res):
    text = open(res, encoding="utf-8").read()
    print(text)
    lua_ok = "ВСЕ ТЕСТЫ ПРОЙДЕНЫ" in text and "FAIL" not in text
else:
    lua_ok = False; print("  (нет результата)")
results.append(lua_ok)

# ---------- 3) целостность ----------
print("== Целостность размеченных файлов ==")
ffprobe = os.path.join(FFB, "ffprobe.exe")
dur0 = run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", b]).stdout.decode().strip()
for name in ("a.mp4", "c.mp4", "Клип — тест 'имя' [1].mp4"):
    f = os.path.join(W, name)
    pr = run([ffprobe, "-v", "error", "-show_entries", "format=duration:format_tags", "-of", "json", f])
    js = pr.stdout.decode("utf-8", "replace")
    dur = re.search(r'"duration":\s*"([^"]+)"', js)
    dec = run([os.path.join(FFB, "ffmpeg.exe"), "-v", "error", "-i", f, "-f", "null", "-"], timeout=180)
    errs = dec.stderr.decode("utf-8", "replace").strip()
    # ffprobe приводит имена тегов к нижнему регистру
    gain = re.search(r'"replaygain_track_gain":\s*"([^"]+)"', js, re.I)
    rep(pr.returncode == 0 and dur is not None and abs(float(dur.group(1)) - float(dur0)) < 0.05
        and dec.returncode == 0 and errs == "" and gain is not None,
        f"{name}: длительность {dur.group(1) if dur else '?'} с, декод без ошибок, тег {gain.group(1) if gain else 'НЕТ'}"
        + ("" if not errs else " | ошибки: " + errs[:120]))

# ---------- 4) VLC применяет теги, записанные движком ----------
print("== VLC применяет записанные теги (звук -> WAV) ==")
cfg = os.path.join(W, "empty.rc"); open(cfg, "w").close()
def render(f, tag):
    wav = os.path.join(W, "out_" + tag + ".wav")
    if os.path.exists(wav): os.remove(wav)
    cmd = [VLC, "-I", "dummy", "--config", cfg, "--no-video", "--aout=afile",
           "--audiofile-file=" + wav, "--audiofile-format=float32",
           "--audio-replay-gain-mode=album", "--audio-replay-gain-default=0",
           "--play-and-exit", f]
    pr = subprocess.Popen(cmd, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)
    try:
        pr.wait(timeout=60)
    except subprocess.TimeoutExpired:
        pr.kill(); pr.wait(timeout=10)
    return wav if os.path.exists(wav) else None
w0 = render(b, "plain")
w1 = render(os.path.join(W, "a.mp4"), "tagged")
w2 = render(os.path.join(W, "c.mp4"), "noilst")
if w0 and w1 and w2:
    l0, l1, l2 = lufs(w0), lufs(w1), lufs(w2)
    rep(abs((l1 - l0) + 3.25) < 0.1, f"тег −3.25 дБ → VLC дал {l1 - l0:+.2f} дБ (файл с существующим ilst)")
    rep(abs((l2 - l0) + 7.75) < 0.1, f"тег −7.75 дБ → VLC дал {l2 - l0:+.2f} дБ (файл, где ilst создан с нуля)")
else:
    rep(False, "рендер не удался")
for f in os.listdir(W):
    if f.endswith(".wav"): os.remove(os.path.join(W, f))
os.remove(cfg)
print("\n== " + ("ИТОГ: ВСЁ ПРОЙДЕНО" if all(results) else "ИТОГ: ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if all(results) else 1)
