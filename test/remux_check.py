# -*- coding: utf-8 -*-
# remux_check.py — сценарий mvmix_remux.ps1 (переконтейнерирование MPEG-TS
# под именем .mp4 в настоящий MP4):
#   1) настоящий MP4 не тронут — «не похож на транспортный поток»;
#   2) MPEG-TS заменён настоящим MP4, оригинал байт-в-байт перенесён в папку
#      <папка клипов>_TS_оригиналы; для клипа из подпапки — в такую же подпапку;
#   3) имя в папке оригиналов занято — оригинал сохранён с добавкой «(2)»;
#   4) негодный файл (мусор с байтами синхронизации; поток без начала — ffmpeg
#      отказывает, причина — первой строкой его вывода) остаётся нетронутым;
#      клип без звуковой дорожки — тоже клип;
#   5) ошибки задания: нет файла, клип вне папки клипов, нет параметров;
#   6) кириллица и спецсимволы в именах.
# После любого исхода рядом с клипом не остаётся .mvmix.part.
# Клипы генерирует ffmpeg (testsrc/sine) — реальная папка клипов не нужна.
# usage: python -I remux_check.py
import hashlib, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlciso
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(T, "remux_tmp")
TOOLS = os.path.join(TMP, "tools [x]")          # пробел и скобки в пути к сценарию
REMUX = os.path.join(TOOLS, "mvmix_remux.ps1")
GEN = os.path.join(TMP, "gen")
CLIPS = os.path.join(TMP, "Клипы")              # кириллица в пути к папке клипов
ORIGS = CLIPS + "_TS_оригиналы"
results = []

def rep(ok, text, extra=""):
    results.append(ok); print(("  OK   " if ok else "  FAIL ") + text + (("  [%s]" % extra) if extra else ""), flush=True)

def ff(args):
    r = subprocess.run([vlciso.FFM, "-v", "error", "-nostdin", "-y", *args], capture_output=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")

def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()

def put(src, rel):
    """копия файла в папку клипов (rel — с подпапками); возвращает путь"""
    dst = os.path.join(CLIPS, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    return dst

def run(lines, tag):
    """задание из строк (путь, «remux», папка клипов) → (код, файл результата, вывод)"""
    job = os.path.join(TMP, "job_%s.txt" % tag)
    info = os.path.join(TMP, "job_%s.info" % tag)
    with open(job, "wb") as f:
        f.write(b"\xef\xbb\xbf" + ("\r\n".join(lines) + "\r\n").encode("utf-8"))
    if os.path.exists(info):
        os.remove(info)
    code, out = vlciso.run_ps(REMUX, "-Job", job, "-Info", info)
    return code, (vlciso.read_text(info) if os.path.exists(info) else None), out

def parts():
    """временные файлы, оставшиеся где-либо в рабочем каталоге"""
    found = []
    for d, _, names in os.walk(TMP):
        found += [os.path.join(d, n) for n in names if n.endswith(".mvmix.part")]
    return found

def is_mp4(path):
    with open(path, "rb") as f:
        return f.read(8)[4:8] == b"ftyp"

# ---------- подготовка ----------
shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(TOOLS); os.makedirs(GEN)
shutil.copyfile(os.path.join(vlciso.PROJECT, "mvmix_remux.ps1"), REMUX)
vlciso._hardlink_or_copy(vlciso.FFM, os.path.join(TOOLS, "ffmpeg.exe"))
real = os.path.join(GEN, "real.mp4")
ts = os.path.join(GEN, "ts.mp4")
m2v = os.path.join(GEN, "m2v.mp4")
noise = os.path.join(GEN, "noise.mp4")
ff(["-f", "lavfi", "-i", "testsrc=size=160x120:rate=25", "-f", "lavfi", "-i",
    "sine=frequency=440:sample_rate=44100", "-t", "3", "-c:v", "libx264", "-preset",
    "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", real])
ff(["-i", real, "-c", "copy", "-f", "mpegts", ts])
ff(["-f", "lavfi", "-i", "testsrc=size=160x120:rate=25", "-t", "2", "-c:v", "mpeg2video", "-f", "mpegts", m2v])
raw = bytearray(os.urandom(188 * 3 + 100000))
raw[0] = raw[188] = raw[376] = 0x47
open(noise, "wb").write(raw)
print("подготовка: mp4 %d байт, ts %d байт" % (os.path.getsize(real), os.path.getsize(ts)))

# ---------- 1. настоящий MP4 ----------
p = put(real, "real.mp4"); h = sha(p)
code, info, out = run([p, "remux", CLIPS], "real")
rep(code == 1 and info == "файл не похож на транспортный поток MPEG-TS",
    "настоящий MP4 отклонён: не транспортный поток", "%s | %s | %s" % (code, info, out[:200]))
rep(sha(p) == h and not parts(), "настоящий MP4 не изменён, .part не осталось")

# ---------- 2. переконтейнирование ----------
name = "TS клип [abc123].mp4"
p = put(ts, name); h = sha(p); size = os.path.getsize(p)
code, info, out = run([p, "remux", CLIPS], "ts")
keep = os.path.join(ORIGS, name)
rep(code == 0 and info == keep, "MPEG-TS под именем .mp4 переконтейнирован, код 0", "%s | %s | %s" % (code, info, out[:300]))
rep(is_mp4(p) and os.path.getsize(p) != size, "на месте клипа — настоящий MP4 (ftyp)")
rep(os.path.exists(keep) and sha(keep) == h, "оригинал байт-в-байт перенесён в папку _TS_оригиналы")
rep(not parts(), "временного .part не осталось")
code, info, out = run([p, "remux", CLIPS], "again")
rep(code == 1 and info == "файл не похож на транспортный поток MPEG-TS",
    "повторно тот же клип уже не MPEG-TS — отклонён", "%s | %s" % (code, info))

# ---------- 3. клип из подпапки, занятое имя ----------
p = put(ts, os.path.join("Подпапка", "X.mp4")); h = sha(p)
code, info, out = run([p, "remux", CLIPS], "sub")
keep = os.path.join(ORIGS, "Подпапка", "X.mp4")
rep(code == 0 and info == keep and os.path.exists(keep) and sha(keep) == h and is_mp4(p),
    "клип из подпапки: оригинал — в той же подпапке папки оригиналов", "%s | %s" % (code, info))

p = put(ts, "Y.mp4"); h = sha(p)
os.makedirs(ORIGS, exist_ok=True)
open(os.path.join(ORIGS, "Y.mp4"), "wb").write(b"previous original")
code, info, out = run([p, "remux", CLIPS], "busy")
keep2 = os.path.join(ORIGS, "Y (2).mp4")
rep(code == 0 and info == keep2 and os.path.exists(keep2) and sha(keep2) == h,
    "имя в папке оригиналов занято — оригинал сохранён как «Y (2).mp4»", "%s | %s" % (code, info))
rep(open(os.path.join(ORIGS, "Y.mp4"), "rb").read() == b"previous original" and is_mp4(p),
    "прежний файл в папке оригиналов не затёрт, клип заменён")

# ---------- 4. негодные файлы ----------
p = put(noise, "bad_noise.mp4"); h = sha(p)
code, info, out = run([p, "remux", CLIPS], "noise")
rep(code == 1 and info == "ffmpeg не читает исходный файл" and sha(p) == h and not parts(),
    "мусор с байтами синхронизации — клип не тронут, код 1", "%s | %s | %s" % (code, info, out[:200]))

p = put(m2v, "без звука.mp4"); h = sha(p)
code, info, out = run([p, "remux", CLIPS], "m2v")
keep = os.path.join(ORIGS, "без звука.mp4")
rep(code == 0 and info == keep and os.path.exists(keep) and sha(keep) == h and is_mp4(p) and not parts(),
    "клип без звуковой дорожки (MPEG-2) — переконтейнирован", "%s | %s | %s" % (code, info, out[:200]))

# поток, обрезанный с середины (нет начала GOP): ffmpeg отказывает — в файле
# результата первая строка его вывода без «[модуль @ адрес]»
raw = open(ts, "rb").read()
headless = os.path.join(GEN, "headless.mp4")
open(headless, "wb").write(raw[188 * 60:])
p = put(headless, "обрывок.mp4"); h = sha(p)
code, info, out = run([p, "remux", CLIPS], "headless")
rep(code == 1 and (info or "").startswith("ffmpeg: non-existing PPS 0 referenced (код ") and sha(p) == h and not parts(),
    "поток без начала — клип не тронут, причина одной строкой", "%s | %s" % (code, (info or "")[:200]))

# ---------- 5. ошибки задания ----------
ghost = os.path.join(CLIPS, "нет такого.mp4")
code, info, out = run([ghost, "remux", CLIPS], "ghost")
rep(code == 1 and (info or "").startswith("нет файла: "), "нет файла — код 1, причина названа", "%s | %s" % (code, info))

other = os.path.join(TMP, "elsewhere", "Z.mp4")
os.makedirs(os.path.dirname(other), exist_ok=True)
shutil.copyfile(ts, other); h = sha(other)
code, info, out = run([other, "remux", CLIPS], "outside")
rep(code == 1 and (info or "").startswith("не удалось определить папку для оригиналов") and sha(other) == h and not parts(),
    "клип вне папки клипов — код 1, клип не тронут", "%s | %s" % (code, info))

code, out = vlciso.run_ps(REMUX)
rep(code == 1, "без параметров — код 1", "%s | %s" % (code, out[:200]))

# ---------- 6. кириллица и спецсимволы ----------
rel = os.path.join("Папка [x] & y", "A & B - 100% [тест] 'имя' (x).mp4")
p = put(ts, rel); h = sha(p)
code, info, out = run([p, "remux", CLIPS], "hard")
keep = os.path.join(ORIGS, rel)
rep(code == 0 and info == keep and os.path.exists(keep) and sha(keep) == h and is_mp4(p) and not parts(),
    "кириллица и спецсимволы (& % [ ] ') в пути и имени", "%s | %s | %s" % (code, info, out[:200]))

print("итог: %d из %d" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
