# -*- coding: utf-8 -*-
# rg_tag_test.py — проверяет на практике, как VLC 3.0.x применяет теги ReplayGain
# из MP4. Строит помеченные копии короткого фрагмента клипа, прогоняет их через
# VLC с выводом звука в WAV и сравнивает громкость/пик с непомеченной копией.
# Оригиналы не трогает. Копии и результаты — во временной папке work.
#
# Теги пишутся библиотекой mutagen в iTunes-схеме (freeform-атомы «----» с
# mean = com.apple.iTunes, данные UTF-8): только её разбирает VLC 3.0.x.
# ffmpeg с -movflags use_metadata_tags пишет схему mdta/keys — VLC её не видит.
#
# Сценарий: основной режим — с «разгоном» (перед файлом играет 5 с тишины,
# чтобы метаданные элемента успели загрузиться, как в реальном плейлисте).
# Режим без разгона — поведение самой первой позиции при запуске.
#
# usage: python -I rg_tag_test.py <clips_dir> <work_dir> <ffmpeg_bin_dir> <vlc.exe> <mutagen_dir>
import sys, os, subprocess, re, shutil

sys.stdout.reconfigure(encoding="utf-8")
# VLC 3.0.x молча игнорирует путь входного файла с прямыми слэшами (D:/...):
# плейлист пуст, "nothing to play", с --play-and-exit процесс висит вечно.
# Поэтому все пути приводим к Windows-виду (только обратные слэши).
clips_dir, work, ffb, vlc, pylib = [os.path.normpath(a) for a in sys.argv[1:6]]
ffmpeg, ffprobe = os.path.join(ffb, "ffmpeg.exe"), os.path.join(ffb, "ffprobe.exe")
os.makedirs(work, exist_ok=True)
sys.path.insert(0, pylib)
import mutagen
from mutagen.mp4 import MP4

LEAD = 5.0          # секунд тишины перед файлом в режиме «с разгоном»


def run(cmd, timeout=120):
    return subprocess.run(cmd, capture_output=True, timeout=timeout,
                          stdin=subprocess.DEVNULL)


def measure(path, skip=0.0):
    """LUFS и истинный пик файла; skip — сколько секунд с начала пропустить"""
    cmd = [ffmpeg, "-hide_banner", "-nostats"]
    if skip > 0:
        cmd += ["-ss", "%.2f" % skip]
    r = run(cmd + ["-i", path, "-vn", "-af", "loudnorm=print_format=json",
                   "-f", "null", "-"])
    s = r.stderr.decode("utf-8", "replace")
    g = lambda k: float(re.search(r'"%s"\s*:\s*"([^"]+)"' % k, s).group(1))
    return g("input_i"), g("input_tp")


# ---------- исходный фрагмент (20 с, только аудио, без метаданных) ----------
# VLC пишет звук в файл в реальном времени: прогон длится ~длину фрагмента
src_name = "Исполнитель - Название.mp4"   # любой клип из clips_dir длительностью от 20 с
src = os.path.join(clips_dir, src_name)
base = os.path.join(work, "base.mp4")
r = run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", src,
         "-map_metadata", "-1", "-map", "0:a:0", "-c:a", "copy",
         "-ss", "30", "-t", "20", base])
assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-400:]

silent = os.path.join(work, "silent.wav")
r = run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "anullsrc=r=44100:cl=stereo", "-t", "%.1f" % LEAD, silent])
assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-400:]

# ---------- помеченные копии (iTunes freeform через mutagen) ----------
# «Заглавные» имена (REPLAYGAIN_TRACK_GAIN …) читает общий путь VLC
# (vlc_audio_replay_gain_MergeFromMeta в es_out.c). «Строчные»
# (replaygain_track_gain …) — только участок демуксера MP4.
def tags_for(names, gain, peak):
    return {names[0]: gain, names[1]: peak, names[2]: gain, names[3]: peak}


UPPER = ("REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK",
         "REPLAYGAIN_ALBUM_GAIN", "REPLAYGAIN_ALBUM_PEAK")
LOWER = ("replaygain_track_gain", "replaygain_track_peak",
         "replaygain_album_gain", "replaygain_album_peak")

variants = {
    # имя: (набор имён, gain, peak)
    "att6":    (UPPER, "-6.00 dB", "1.36"),    # ослабление
    "boost10": (UPPER, "+10.00 dB", "0.60"),  # усиление: peak 0.60 => потолок +4.44 дБ
    "zero":    (UPPER, "0.00 dB", "1.00"),    # ровно 0
    "att6low": (LOWER, "-6.00 dB", "1.36"),   # строчные имена
}
for name, (names, gain, peak) in variants.items():
    out = os.path.join(work, name + ".mp4")
    shutil.copyfile(base, out)
    f = MP4(out)
    for k, v in tags_for(names, gain, peak).items():
        f["----:com.apple.iTunes:" + k] = [v.encode("ascii")]
    f.save()
    raw = open(out, "rb").read()
    print(f"{name}.mp4: iTunes mean — {raw.count(b'com.apple.iTunes')} вхожд., "
          f"заглавных имён {raw.count(b'REPLAYGAIN_')}, "
          f"строчных {raw.count(b'replaygain_')}; gain={gain}, peak={peak}")

# ---------- прогон через VLC: звук -> WAV ----------
empty_cfg = os.path.join(work, "empty.rc")
open(empty_cfg, "w").close()


def vlc_render(mp4, mode, default=0.0, preamp=0.0, tag="", lead=True):
    wav = os.path.join(work, "out_" + tag + ".wav")
    if os.path.exists(wav):
        os.remove(wav)
    log = os.path.join(work, "vlc_" + tag + ".log")
    cmd = [vlc, "-I", "dummy", "--config", empty_cfg, "--no-video", "-vv",
           "--aout=afile", "--audiofile-file=" + wav,
           "--audiofile-format=float32",
           "--audio-replay-gain-mode=" + mode,
           "--audio-replay-gain-default=" + str(default),
           "--audio-replay-gain-preamp=" + str(preamp),
           "--play-and-exit"]
    if lead:
        cmd.append(silent)
    cmd.append(mp4)
    # stdin изолируем; вывод — в файл (без пайпов)
    with open(log, "wb") as lf:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                             stdout=lf, stderr=lf)
        try:
            p.wait(timeout=75)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=10)
            return None, "TIMEOUT"
    err = open(log, "rb").read().decode("utf-8", "replace")
    if "[mvmix]" in err:
        return None, "плагин MV Mix загрузился — тест нечистый"
    if not os.path.exists(wav) or os.path.getsize(wav) < 1000:
        return None, "нет WAV"
    return measure(wav, LEAD + 0.4 if lead else 0.0), "ok"


# (тег, вариант, режим, default, преамп, разгон, описание)
cases = [
    ("base",           "base",    "track", 0.0,  0.0, True,  "без тегов"),
    ("default5",       "base",    "track", -5.0, 0.0, True,  "без тегов, default=-5"),
    ("att6_track",     "att6",    "track", 0.0,  0.0, True,  "тег −6 дБ (заглавные), track"),
    ("att6_album",     "att6",    "album", 0.0,  0.0, True,  "тег −6 дБ (заглавные), album"),
    ("att6_none",      "att6",    "none",  0.0,  0.0, True,  "тег −6 дБ (заглавные), none"),
    ("att6_preamp",    "att6",    "track", 0.0,  4.0, True,  "тег −6 дБ + преамп +4"),
    ("boost10_track",  "boost10", "track", 0.0,  0.0, True,  "тег +10 дБ, peak 0.60 (потолок +4.4)"),
    ("zero_track",     "zero",    "track", -5.0, 0.0, True,  "тег ровно 0.00 дБ, default=-5"),
    ("att6low_track",  "att6low", "track", 0.0,  0.0, True,  "тег −6 дБ (СТРОЧНЫЕ имена), track"),
    ("att6_immediate", "att6",    "track", 0.0,  0.0, False, "тег −6 дБ, запуск сразу (без разгона)"),
]
res = {}
for tag, variant, mode, default, preamp, lead, desc in cases:
    m, status = vlc_render(os.path.join(work, variant + ".mp4"),
                           mode, default, preamp, tag, lead)
    res[tag] = (m, desc)
    text = ("LUFS %.2f, пик %.2f" % m) if m else status
    print(f"{desc:46s} → {text}")

print("\n=== разница с «без тегов», дБ ===")
b = res["base"][0]
for tag, (m, desc) in res.items():
    if m and b and tag != "base":
        print(f"{desc:46s} Δ громкость {m[0] - b[0]:+6.2f}   Δ пик {m[1] - b[1]:+6.2f}")
