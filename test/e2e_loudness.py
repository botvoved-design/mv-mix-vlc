# -*- coding: utf-8 -*-
# e2e_loudness.py — тест перехода «самый тихий клип ↔ самый громкий клип»
# на РЕАЛЬНЫХ файлах папки разработчика (экстремумы по таблице
# громкости; папка и имена файлов — в test\local_paths.txt, ключи clips, quiet, loud):
#   тихий   самый тихий клип папки                  −22.75 LUFS, TP −9.72
#   громкий самый громкий клип папки                −5.31 LUFS, TP +2.66
# Разница громкости до выравнивания: 17.4 дБ.
#
# 1) движок при сборке плейлиста размечает оба клипа (изолированный профиль,
#    копии файлов; реальный %APPDATA%\vlc не трогается);
# 2) VLC в режиме ReplayGain album (как прописывает установщик) проигрывает
#    начало и конец каждого клипа, звук пишется в WAV;
# 3) по корреляции огибающих находится, какой именно участок источника
#    прозвучал в записи (VLC трактует --start-time/--stop-time по-своему);
#    измеряется громкость (EBU R128) записи и того же участка без поправки:
#    применённая поправка должна совпасть с меткой, скачок громкости на
#    переходе «тихий → громкий» и «громкий → тихий» — уменьшиться на разницу
#    меток, пики на выходе — не выше −1 dBTP.
# Если записи cap_*.wav уже есть — фазы 1–2 пропускаются (только анализ).
# usage: python -I e2e_loudness.py
import json, math, os, re, shutil, struct, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import vlciso
vlciso.suppress_error_ui()
VLC, FFM = vlciso.VLC, vlciso.FFM
FFPROBE = FFM.replace("ffmpeg.exe", "ffprobe.exe")
E = os.path.join(T, "e2e_loud")
CLIPS = os.path.join(E, "clips")
import localcfg
BAR = localcfg.need("clips")   # реальная папка этой машины (test\local_paths.txt)
WIN = 40                                   # секунд: начало и конец каждого клипа
QUIET = localcfg.need("quiet")   # самый тихий клип папки
LOUD = localcfg.need("loud")    # самый громкий клип папки
LABEL = {QUIET: "тихий", LOUD: "громкий"}
results = []
def rep(ok, text, extra=None):
    results.append(ok)
    print(("  OK   " if ok else "  FAIL ") + text + ("" if extra is None else "  [%s]" % extra), flush=True)
def run(cmd, timeout=600):
    return subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)

def loudness(path, ss=None, t=None):
    """(LUFS, dBTP) файла или участка [ss, ss+t) по ffmpeg loudnorm"""
    cmd = [FFM, "-hide_banner", "-nostats"]
    if ss is not None: cmd += ["-ss", "%.3f" % ss]
    if t is not None: cmd += ["-t", "%.3f" % t]
    cmd += ["-i", path, "-vn", "-sn", "-dn", "-map", "0:a:0", "-af", "loudnorm=print_format=json", "-f", "null", "-"]
    r = run(cmd)
    m = re.search(r"\{[^{}]*\}", r.stderr.decode("utf-8", "replace"), re.S)
    j = json.loads(m.group(0))
    return float(j["input_i"]), float(j["input_tp"])

def momentary(path):
    """моментальная громкость (400 мс) каждые 100 мс по ebur128 — огибающая"""
    r = run([FFM, "-hide_banner", "-nostats", "-i", path, "-vn", "-sn", "-dn", "-map", "0:a:0",
             "-af", "ebur128", "-f", "null", "-"])
    out = []
    for m in re.finditer(r"\] t:\s*([\d\.]+)\s+TARGET:\s*-?\d+ LUFS\s+M:\s*(-?[\d\.]+|-inf)",
                         r.stderr.decode("utf-8", "replace")):
        out.append((float(m.group(1)), -120.0 if m.group(2) == "-inf" else float(m.group(2))))
    return out

def duration(path):
    r = run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path])
    return float(r.stdout.decode().strip())

def rg_tags(path):
    data = open(path, "rb").read()
    def boxes(s, e):
        out, p = [], s
        while p + 8 <= e:
            size, typ = struct.unpack(">I4s", data[p:p + 8]); hdr = 8
            if size == 1: size = struct.unpack(">Q", data[p + 8:p + 16])[0]; hdr = 16
            elif size == 0: size = e - p
            if size < hdr: break
            out.append((p, size, typ, hdr)); p += size
        return out
    mo = next((b for b in boxes(0, len(data)) if b[2] == b"moov"), None)
    ud = me = il = None
    if mo: ud = next((b for b in boxes(mo[0] + mo[3], mo[0] + mo[1]) if b[2] == b"udta"), None)
    if ud: me = next((b for b in boxes(ud[0] + ud[3], ud[0] + ud[1]) if b[2] == b"meta"), None)
    if me: il = next((b for b in boxes(me[0] + me[3] + 4, me[0] + me[1]) if b[2] == b"ilst"), None)
    if not il: return None
    tags = {}
    for a in boxes(il[0] + il[3], il[0] + il[1]):
        if a[2] != b"----": continue
        name = value = None
        for sb in boxes(a[0] + a[3], a[0] + a[1]):
            if sb[2] == b"name": name = data[sb[0] + sb[3] + 4:sb[0] + sb[1]].decode("utf-8", "replace")
            if sb[2] == b"data": value = data[sb[0] + sb[3] + 8:sb[0] + sb[1]].decode("utf-8", "replace")
        if name and value: tags[name.upper()] = value
    g = re.match(r"\s*([+\-]?\d+\.?\d*)", tags.get("REPLAYGAIN_TRACK_GAIN", ""))
    p = re.match(r"\s*([+\-]?\d+\.?\d*)", tags.get("REPLAYGAIN_TRACK_PEAK", ""))
    return (float(g.group(1)), float(p.group(1))) if g and p else None

def render(path, ss, t, cap):
    """VLC (ReplayGain album, громкость 100%) играет участок [ss, ss+t), звук -> WAV"""
    if os.path.exists(cap): os.remove(cap)
    p = subprocess.Popen([VLC, "-I", "dummy", "--dummy-quiet", "--extraintf=", "--no-video", "--play-and-exit",
                          "--aout=afile", "--audiofile-file=" + cap, "--audiofile-format=float32",
                          "--audio-replay-gain-mode=album", "--audio-replay-gain-default=0",
                          "--audio-replay-gain-preamp=0", "--volume=256",
                          "--start-time=%g" % ss, "--stop-time=%g" % (ss + t), path],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p.wait(timeout=t + 60)
    except subprocess.TimeoutExpired:
        p.kill(); p.wait()
    return cap

def locate(rec, src):
    """где запись лежит в источнике: максимум нормированной корреляции
    моментальных огибающих (шаг источниковой огибающей = 0.1 с)"""
    r = [v for _, v in rec]
    # вырезаем тишину по краям
    idx = [i for i, v in enumerate(r) if v > -80]
    if len(idx) < 10: return None
    i0, i1 = idx[0], idx[-1] + 1
    seg = r[i0:i1]
    m = sum(seg) / len(seg)
    s0 = [x - m for x in seg]
    rr = sum(x * x for x in s0[::2])
    best, bo = -2.0, 0
    for k in range(0, len(src) - len(seg)):
        w = [src[k + i][1] for i in range(0, len(seg), 2)]
        mw = sum(w) / len(w)
        num = sum(a * (b - mw) for a, b in zip(s0[::2], w))
        ss = sum((b - mw) ** 2 for b in w)
        if ss > 0 and num / math.sqrt(rr * ss) > best:
            best, bo = num / math.sqrt(rr * ss), k
    # позиции в секундах: в записи и в источнике
    return rec[i0][0], rec[i1 - 1][0] + 0.1, src[bo][0], src[bo + len(seg) - 1][0] + 0.1, best

# ---------------------------------------------------------------- 1) движок размечает
caps_exist = all(os.path.exists(os.path.join(E, "cap_%s_%s.wav" % (l, p))) for l in ("тихий", "громкий") for p in ("начало", "конец"))
if caps_exist and os.path.isdir(CLIPS) and all(rg_tags(os.path.join(CLIPS, n)) for n in (QUIET, LOUD)):
    print("записи и размеченные файлы уже есть — только анализ", flush=True)
else:
    shutil.rmtree(E, ignore_errors=True); os.makedirs(CLIPS)
    for name in (QUIET, LOUD):
        # копия БЕЗ меток громкости: реальные клипы уже размечены, поэтому не
        # копируем, а перемуксиваем без метаданных — движку есть что разметить
        src, dst = os.path.join(BAR, name), os.path.join(CLIPS, name)
        r = run([FFM, "-hide_banner", "-nostdin", "-y", "-i", src, "-map_metadata", "-1", "-c", "copy", dst], 300)
        if not (r.returncode == 0 and rg_tags(dst) is None):
            sys.exit("не получилось сделать копию без меток: " + name)
    iso = vlciso.make_profile(E, "loud")
    iso["put_cfg"](["folder=" + CLIPS, "window=10", "poll=2", "recursive=no", "folder_sync=no",
                    "hide_track_title=yes", "fixed_video_window=yes", "restart_on_stop=yes", "takeover=always",
                    "target_lufs=-16", ""])
    vlciso.write_observer(iso["intf"], os.path.join(E, "obs.tsv"))
    print("движок: сборка плейлиста с разметкой двух реальных клипов (замер ffmpeg)...", flush=True)
    vlc = vlciso.launch(["-I", "dummy", "--extraintf", "luaintf{intf=%s}:luaintf{intf=mvmix_obs}" % vlciso.ENGINE_INTF,
                         "--no-video", "--aout=dummy", "--file-logging", "--logmode", "text",
                         "--logfile", os.path.join(E, "vlc.log"), "--verbose", "1"], iso["env"])
    t0 = time.time()
    text = ""
    while time.time() - t0 < 300:
        if vlc.poll() is not None:
            break
        try:
            text = open(iso["result"], encoding="utf-8", errors="replace").read()
        except OSError:
            text = ""
        if "завершено" in text or "остановлено" in text:
            break
        time.sleep(0.5)
    time.sleep(3)
    if vlc.poll() is None:
        vlc.kill(); vlc.wait(timeout=10)
    vlciso.stop_workers(iso["env"], iso["prof"])
    print("  результат движка: " + text.strip() + "  (%.0f с)" % (time.time() - t0))
    rep("завершено: размечено 2, ошибок 0 (из 2)" in text, "оба клипа размечены движком при сборке плейлиста", text.strip())
    for label, name in (("тихий", QUIET), ("громкий", LOUD)):
        path = os.path.join(CLIPS, name)
        dur = duration(path)
        for part, ss in (("начало", 0.0), ("конец", max(0.0, dur - WIN))):
            render(path, ss, WIN, os.path.join(E, "cap_%s_%s.wav" % (label, part)))
            print("  записан %s/%s" % (label, part), flush=True)

tags, meas = {}, {}
for name in (QUIET, LOUD):
    path = os.path.join(CLIPS, name)
    tags[name] = rg_tags(path)
    meas[name] = loudness(path)
    lufs, tp = meas[name]
    exp_gain, exp_peak = round(-16 - lufs, 2), round(10 ** ((tp + 1) / 20), 6)
    ok = tags[name] is not None and abs(tags[name][0] - exp_gain) <= 0.011 and abs(tags[name][1] - exp_peak) < 2e-6
    rep(ok, "%s: метка %+0.2f дБ (расчёт %+0.2f), пик %.3f — замер %.2f LUFS" % (
        LABEL[name], tags[name][0] if tags[name] else 0, exp_gain, tags[name][1] if tags[name] else 0, lufs))

# ---------------------------------------------------------------- 2) анализ записей
src_env = {n: momentary(os.path.join(CLIPS, n)) for n in (QUIET, LOUD)}
rows = {}
for name in (QUIET, LOUD):
    for part in ("начало", "конец"):
        cap = os.path.join(E, "cap_%s_%s.wav" % (LABEL[name], part))
        loc = locate(momentary(cap), src_env[name])
        if not loc:
            rep(False, "%s/%s: запись пуста" % (LABEL[name], part)); continue
        r0, r1, s0, s1, corr = loc
        out = loudness(cap)
        raw = loudness(os.path.join(CLIPS, name), s0, s1 - s0)
        rows[(name, part)] = {"out": out, "raw": raw, "range": (s0, s1), "corr": corr}
        print("  %s/%s: прозвучал участок источника %.1f–%.1f с (корр. %.2f): без поправки %.2f LUFS, пик %+.2f -> в VLC %.2f LUFS, пик %+.2f dBTP" % (
            LABEL[name], part, s0, s1, corr, raw[0], raw[1], out[0], out[1]), flush=True)

for (name, part), r in rows.items():
    tag, peak = tags[name]
    applied = min(tag, -20 * math.log10(peak))            # VLC ограничивает поправку пиком
    gain = r["out"][0] - r["raw"][0]
    rep(abs(gain - applied) <= 0.2, "%s/%s: VLC применил поправку %+.2f дБ (метка %+0.2f)" % (LABEL[name], part, gain, applied))
    rep(r["out"][1] <= -1.0, "%s/%s: пик на выходе %+.2f dBTP (не выше −1)" % (LABEL[name], part, r["out"][1]))

for a, b, title in ((QUIET, LOUD, "тихий → громкий"), (LOUD, QUIET, "громкий → тихий")):
    raw_jump = rows[(b, "начало")]["raw"][0] - rows[(a, "конец")]["raw"][0]
    out_jump = rows[(b, "начало")]["out"][0] - rows[(a, "конец")]["out"][0]
    rep(abs((out_jump - raw_jump) - (tags[b][0] - tags[a][0])) <= 0.4,
        "переход %s: скачок громкости %.1f дБ -> %.1f дБ (сдвиг %.1f = разница меток)" % (
            title, raw_jump, out_jump, out_jump - raw_jump))
whole_before = meas[LOUD][0] - meas[QUIET][0]
whole_after = (meas[LOUD][0] + tags[LOUD][0]) - (meas[QUIET][0] + tags[QUIET][0])
rep(abs(whole_after) <= 1.0, "громкость целых клипов после выравнивания: %.2f и %.2f LUFS (разница %.2f дБ; было %.2f дБ)" % (
    meas[QUIET][0] + tags[QUIET][0], meas[LOUD][0] + tags[LOUD][0], whole_after, whole_before))
print("\n== " + ("ПЕРЕХОД ТИХИЙ ↔ ГРОМКИЙ: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
