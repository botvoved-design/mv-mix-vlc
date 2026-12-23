# -*- coding: utf-8 -*-
# e2e_tagging.py — сквозной тест разметки НАСТОЯЩИМ движком в VLC
# (изолированный профиль, см. vlciso.py: реальный %APPDATA%\vlc не трогается).
#
# Финальная модель: теги пишутся ТОЛЬКО при сборке/пересборке плейлиста и
# только в файлы с пустыми тегами; во время воспроизведения ничего не
# пишется. Проверяется по файлам и по наблюдающему intf-скрипту:
#   1) старт VLC: сборка ждёт разметки (3 из 4 файлов; файл без аудио —
#      ошибка), затем играет; теги совпадают с независимым замером;
#   2) конец прохода: пересборка БЕЗ записи в файлы (время изменения тех же);
#   3) новый файл в папке: размечается при следующей пересборке, прочие нет;
#   4) команда из окна настроек (mvmix.reload): пересборка без записи;
#   5) «Остановить» в окне прогресса: разметка остановлена, плейлист всё
#      равно собран и играет; недоразмеченное доразмечается при следующей
#      пересборке;
#   6) во время разметки в VLC открыт чужой файл: разметка останавливается,
#      файл играет до конца, автоплейлист после него сам не включается —
#      команда из окна запускает его, недоразмечанное доразмечается;
#   8) транспортный поток MPEG-TS под именем .mp4: при пересборке
#      переконтейнируется в настоящий MP4 (оригинал — в папку
#      <папка клипов>_TS_оригиналы) и размечается; негодный файл не тронут.
# VLC: --no-video (с фиктивным видеовыходом и аппаратным D3D11-декодером
# падает сам VLC 3.0.24), --aout=dummy (реальное время, без звука).
# usage: python -I e2e_tagging.py
#   кириллический профиль (как «C:\Users\Иван Петров»): папка клипов и профиль —
#   с кириллицей; тестовые Lua-скрипты — только в ASCII-каталоге (VLC не читает
#   кириллицу в переменной окружения VLC_DATA_PATH):
#   MV_TEST_E='...\e2e_cyr_Иван Петров' MV_TEST_DATA='...\e2e_cyr_aux\data' python -I e2e_tagging.py
import os, re, shutil, struct, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import vlciso
vlciso.suppress_error_ui()
# корень теста можно перенести (MV_TEST_E): например, в путь с кириллицей и
# пробелами — как профиль пользователя «C:\Users\Иван Петров\AppData".
# Разделители нормализуем: путь папки попадает в mvmix.cfg как есть, а адрес
# файла в VLC строится по нему — годится только вид Windows (D:\…)
E = os.path.normpath(os.environ.get("MV_TEST_E") or os.path.join(T, "e2e_tag"))
SRC = os.path.join(E, "src")            # нетронутые фрагменты (эталоны)
CLIPS = os.path.join(E, "Папка клипов")  # папка, которую видит движок (кириллическое имя)
FFM = vlciso.FFM
import localcfg
BAR = localcfg.need("clips")   # папка реальных клипов этой машины (test\local_paths.txt)
results = []
def rep(ok, text, extra=None):
    results.append(ok)
    print(("  OK   " if ok else "  FAIL ") + text + ("" if extra is None else "  [%s]" % extra), flush=True)
def run(cmd, timeout=180):
    return subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)

NAMES = {
    "A": "Loud Clip.mp4",                      # громкий, 10 с
    "B": "Quiet Clip.mp4",                     # тихий, 14 с
    "C": "No Audio Clip.mp4",                  # без звуковой дорожки
    "D": "D & Co 100% [тест] 'имя'.mp4",       # сложное имя, 8 с
}
CLIP_PATHS = {k: os.path.join(CLIPS, v) for k, v in NAMES.items()}
PASS_SECS = 10 + 14 + 6 + 8 + 6               # проход по 4 клипам с запасом

def make(src_name, ss, t, dst, extra=()):
    r = run([FFM, "-y", "-hide_banner", "-loglevel", "error", "-i", os.path.join(BAR, src_name),
             *extra, "-c", "copy", "-ss", str(ss), "-t", str(t), dst])
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-300:]

def rg_tags(path):
    """независимое чтение ReplayGain из MP4 (iTunes-схема): (gain, peak) | None"""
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

def measure(path):
    r = run([FFM, "-hide_banner", "-nostats", "-i", path, "-vn", "-sn", "-dn", "-map", "0:a:0",
             "-af", "loudnorm=print_format=json", "-f", "null", "-"])
    s = r.stderr.decode("utf-8", "replace")
    m = re.search(r'"input_i"\s*:\s*"([^"]+)"', s); tp = re.search(r'"input_tp"\s*:\s*"([^"]+)"', s)
    return (float(m.group(1)), float(tp.group(1))) if m and tp else None

class VlcDied(Exception):
    pass

# ---------------------------------------------------------------- подготовка
shutil.rmtree(E, ignore_errors=True); os.makedirs(SRC); os.makedirs(CLIPS)
# клипы-источники фрагментов — test\local_paths.txt (src_a … src_e)
make(localcfg.need("src_a"), 30, 10, os.path.join(SRC, NAMES["A"]))
make(localcfg.need("src_b"), 40, 14, os.path.join(SRC, NAMES["B"]))
make(localcfg.need("src_d"), 20, 8, os.path.join(SRC, NAMES["D"]))
make(localcfg.need("src_c"), 60, 6, os.path.join(SRC, NAMES["C"]), extra=("-an",))
for i in range(9):
    make(localcfg.need("src_e"), 10 + 10 * i, 7, os.path.join(SRC, "E%d.mp4" % i))
FOREIGN_DIR = os.path.join(E, "foreign"); os.makedirs(FOREIGN_DIR)
FOREIGN = os.path.join(FOREIGN_DIR, "Foreign Clip.mp4")
shutil.copyfile(os.path.join(SRC, "E8.mp4"), FOREIGN)
for k in "ABCD":
    shutil.copyfile(os.path.join(SRC, NAMES[k]), CLIP_PATHS[k])
ref = {k: measure(os.path.join(SRC, NAMES[k])) for k in "ABD"}
ref["E0"] = measure(os.path.join(SRC, "E0.mp4"))
print("эталонные замеры (LUFS, dBTP):", {k: ref[k] for k in ("A", "B", "D", "E0")}, flush=True)

iso = vlciso.make_profile(E, "tagging")
RESULT = iso["result"]
PROGRESS, CANCEL = os.path.join(iso["work"], "progress.txt"), os.path.join(iso["work"], "cancel.txt")
RELOAD = os.path.join(iso["prof"], "mvmix.reload")
iso["put_cfg"]([
    "folder=" + CLIPS, "window=10", "poll=2", "recursive=no", "folder_sync=no",
    "hide_track_title=yes", "fixed_video_window=yes", "restart_on_stop=yes",
    "target_lufs=-16", ""])
# служебные файлы теста (наблюдатель, журнал VLC, команды) — рядом с тестовыми
# Lua-скриптами: при кириллическом E это ASCII-каталог (MV_TEST_DATA)
W = os.path.dirname(iso["data"])
OBS = os.path.join(W, "obs.tsv")
logf = os.path.join(W, "vlc.log")
vlciso.write_observer(iso["intf"], OBS)
# исполнитель команд теста: «playforeign <путь>» — добавить чужой файл в плейлист и включить его
ACT = os.path.join(W, "act.txt")
open(os.path.join(iso["intf"], "mvmix_act.lua"), "w", encoding="utf-8").write(r'''
local CMD = [[__CMD__]]
local last = nil
pcall(function()
  while true do
    local f = io.open(CMD, "r")
    if f then
      local cmd = f:read("*l") or ""
      f:close()
      pcall(os.remove, CMD)   -- в пути кириллица: стандартный os.remove может не сработать
      local path = cmd ~= last and cmd:match("^playforeign%s+(.+)$") or nil
      if path then
        last = cmd
        local ok, uri = pcall(vlc.strings.make_uri, path)
        if ok and uri then
          pcall(vlc.playlist.enqueue, {{ path = uri }})
          local ok2, pl = pcall(vlc.playlist.get, "playlist", false)
          if ok2 and pl and pl.children and pl.children[#pl.children] then
            vlc.playlist.gotoitem(pl.children[#pl.children].id)
          end
        end
      end
    end
    vlc.misc.mwait(vlc.misc.mdate() + 100000)
  end
end)
'''.replace("__CMD__", ACT))
vlc = vlciso.launch(["-I", "dummy", "--extraintf", "luaintf{intf=%s}:luaintf{intf=mvmix_obs}:luaintf{intf=mvmix_act}" % vlciso.ENGINE_INTF,
                     "--no-video", "--aout=dummy",
                     "--file-logging", "--logmode", "text", "--logfile", logf, "--verbose", "1"],
                    iso["env"])

def tick():
    if vlc.poll() is not None:
        raise VlcDied("VLC завершился с кодом 0x%08X" % (vlc.returncode & 0xFFFFFFFF))

def result_state():
    """(mtime, текст) файла результата разметки; (0, '') если его нет"""
    try:
        return os.path.getmtime(RESULT), open(RESULT, encoding="utf-8", errors="replace").read()
    except OSError:
        return 0.0, ""

def wait_result(want, timeout):
    """дождаться текста want в файле результата; mtime файла | None"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        tick()
        mt, text = result_state()
        if want in text:
            return mt
        time.sleep(0.25)
    return None

def obs_rows():
    rows = []
    try:
        for ln in open(OBS, encoding="utf-8", errors="replace"):
            r = ln.rstrip("\n").split("\t")
            if len(r) >= 6: rows.append(r)
    except OSError:
        pass
    return rows

def playing():
    return [r for r in obs_rows() if r[1] == "playing"]

def last_first():
    rows = playing()
    return int(rows[-1][4]) if rows else None

def playlist_totals():
    return sorted({int(r[5]) for r in playing()})

def wait_rebuild(first_before, timeout):
    """дождаться пересборки: во время игры id первого элемента сменился"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        tick()
        f = last_first()
        if f is not None and f != first_before:
            return True
        time.sleep(0.2)
    return False

def wait_total(want, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        tick()
        if want in playlist_totals():
            return True
        time.sleep(0.2)
    return False

def tag_ok(name, exp_gain, exp_peak, tol=0.011):
    tg = rg_tags(os.path.join(CLIPS, name))
    return tg is not None and abs(tg[0] - exp_gain) <= tol and abs(tg[1] - exp_peak) < 2e-6, tg

try:
    # ------------------------------------------------ 1) старт VLC: сборка ждёт разметки
    mt1 = wait_result("завершено: размечено 3, ошибок 1 (из 4)", 150)
    rep(mt1 is not None, "старт VLC: размечено 3 из 4, файл без аудиодорожки — ошибка",
        result_state()[1].strip())
    for k in "ABD":
        exp_gain, exp_peak = round(-16 - ref[k][0], 2), round(10 ** ((ref[k][1] + 1) / 20), 6)
        ok, tg = tag_ok(NAMES[k], exp_gain, exp_peak)
        rep(ok, f"{k}: тег gain={tg and tg[0]} (расчёт {exp_gain}), peak={tg and tg[1]}")
    rep(rg_tags(CLIP_PATHS["C"]) is None, "файл без аудиодорожки остался без тегов")
    t0 = time.time()
    while last_first() is None and time.time() - t0 < 30:
        tick(); time.sleep(0.2)
    rows = playing()
    # время старта игры по системным часам наблюдающего: его мс-метки
    # считаются от старта VLC, поэтому сравниваем с временем записи результата
    # иначе: пока не было «playing», файл результата уже существовал
    rep(rows and mt1 is not None, "плейлист из 4 файлов играет после разметки", "размеры: %s" % playlist_totals())
    rep(4 in playlist_totals(), "в плейлисте 4 файла", "размеры: %s" % playlist_totals())
    first0 = last_first()
    # собственный журнал плагина (mvmix.log в профиле): дата и уровень в каждой
    # строке, строка запуска, «размечен» по каждому клипу, причина ошибки по клипу
    raw_log = b""
    try:
        with open(os.path.join(iso["prof"], "mvmix.log"), "rb") as fh:
            raw_log = fh.read()
    except OSError:
        pass
    log_lines = [ln for ln in raw_log.decode("utf-8-sig", errors="replace").splitlines() if ln.strip()]
    dated = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \[(INFO|WARN|ERROR)\] ")
    rep(raw_log[:3] == b"\xef\xbb\xbf" and bool(log_lines) and all(dated.match(ln) for ln in log_lines),
        "журнал mvmix.log: UTF-8 с BOM, каждая строка с датой и уровнем", "%d строк" % len(log_lines))
    rep(any("запущен (VLC 3." in ln for ln in log_lines)
        and all(any(("размечен: " + os.path.splitext(NAMES[k])[0]) in ln for ln in log_lines) for k in "ABD"),
        "журнал: строка запуска и «размечен» по каждому размеченному клипу")
    bad = [ln for ln in log_lines if "разметка: No Audio Clip " in ln and "[WARN] " in ln]
    rep(len(bad) == 1 and " — в клипе нет звуковой дорожки" in bad[0] if bad else False,
        "журнал: ошибка по клипу с понятной причиной", bad and bad[0][20:])
    mt_first = {k: os.path.getmtime(CLIP_PATHS[k]) for k in "ABCD"}

    # ------------------------------------------------ 2) конец прохода: пересборка без записи
    rep(wait_rebuild(first0, PASS_SECS + 25), "конец прохода: плейлист пересобран")
    rep(result_state()[0] == mt1, "пересборка без новых файлов не пишет теги (файл результата не менялся)")
    rep(all(os.path.getmtime(CLIP_PATHS[k]) == mt_first[k] for k in "ABD"), "время изменения файлов то же")

    # ------------------------------------------------ 3) новый файл в папке
    shutil.copyfile(os.path.join(SRC, "E0.mp4"), os.path.join(CLIPS, "E0.mp4"))
    first1 = last_first()
    mt3 = wait_result("завершено: размечено 1, ошибок 0 (из 1)", PASS_SECS + 40)
    rep(mt3 is not None, "новый файл размечен при следующей пересборке (и только он)",
        result_state()[1].strip())
    ok, tg = tag_ok("E0.mp4", round(-16 - ref["E0"][0], 2), round(10 ** ((ref["E0"][1] + 1) / 20), 6))
    rep(ok, f"E0: тег gain={tg and tg[0]} (расчёт {round(-16 - ref['E0'][0], 2)})")
    rep(all(os.path.getmtime(CLIP_PATHS[k]) == mt_first[k] for k in "ABD"), "старые файлы не тронуты")
    rep(wait_total(5, 20), "пересобранный плейлист содержит 5 файлов", "размеры: %s" % playlist_totals())

    # ------------------------------------------------ 4) команда из окна настроек
    time.sleep(2.0)
    first2 = last_first()
    open(RELOAD, "wb").write(b"rebuild\r\n")
    rep(wait_rebuild(first2, 15), "команда «пересобрать сейчас»: пересборка в течение секунд")
    rep(result_state()[0] == mt3, "команда не переписывает уже размеченные файлы")

    # ------------------------------------------------ 5) «Остановить» в окне прогресса
    for i in range(1, 6):
        shutil.copyfile(os.path.join(SRC, "E%d.mp4" % i), os.path.join(CLIPS, "E%d.mp4" % i))
    t0, cancelled = time.time(), False
    while time.time() - t0 < PASS_SECS + 60:
        tick()
        try:
            if open(PROGRESS, encoding="utf-8", errors="replace").read().split("\t")[1:2] == ["5"]:
                open(CANCEL, "w").write("1")      # как кнопка «Остановить»
                cancelled = True
                break
        except OSError:
            pass
        time.sleep(0.1)
    rep(cancelled, "в окне прогресса 5 новых файлов — нажата «Остановить»")
    mt5 = wait_result("остановлено: размечено", 60)
    rep(mt5 is not None, "разметка остановлена: " + (result_state()[1].strip() if mt5 else "нет результата"))
    t0 = time.time()
    mt6 = None
    while time.time() - t0 < PASS_SECS + 60:
        tick()
        mt6 = wait_result("завершено: размечено", 1)
        if mt6 is not None and mt6 != mt5:
            break
        time.sleep(0.5)
    rep(mt6 is not None and mt6 != mt5, "недоразмеченное доразмечается при следующей пересборке: " + result_state()[1].strip())
    rep(all(rg_tags(os.path.join(CLIPS, "E%d.mp4" % i)) is not None for i in range(6)),
        "в итоге все 6 новых файлов с тегами")

    # ------------------------------------------------ 6) во время разметки в VLC открыт чужой файл
    mt6 = result_state()[0]
    for i in range(6, 9):
        shutil.copyfile(os.path.join(SRC, "E%d.mp4" % i), os.path.join(CLIPS, "E%d.mp4" % i))
    t0, seen = time.time(), False
    while time.time() - t0 < PASS_SECS + 60:
        tick()
        try:
            if open(PROGRESS, encoding="utf-8", errors="replace").read().split("\t")[1:2] == ["3"]:
                seen = True
                break
        except OSError:
            pass
        time.sleep(0.1)
    rep(seen, "6: началась разметка 3 новых файлов")
    open(ACT, "w", encoding="utf-8").write("playforeign " + FOREIGN + "\n")   # UTF-8: в пути есть кириллица
    mt7 = wait_result("остановлено: размечено", 60)
    rep(mt7 is not None and mt7 != mt6, "6: разметка остановлена, чужому файлу не мешают: " + result_state()[1].strip())
    foreign_played = False
    t0 = time.time()
    while time.time() - t0 < 12:
        tick()
        try:
            foreign_played = foreign_played or any("Foreign" in r[2] for r in obs_rows() if r[1] == "playing")
        except OSError:
            pass
        time.sleep(0.2)
    rep(foreign_played, "6: чужой файл играет")
    def dur(path):
        """самая короткая дорожка клипа, секунды (ffprobe): у тестовых фрагментов
        звук длиннее видео (7 и 6 с), и VLC заканчивает ввод по короткой"""
        r = subprocess.run([os.path.join(os.path.dirname(vlciso.FFM), "ffprobe.exe"), "-v", "error", "-show_entries",
                            "stream=duration", "-of", "csv=p=0", path], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        ds = [float(x) for x in r.stdout.decode("utf-8", "replace").split() if x.strip()]
        return min(ds) if ds else 0.0
    f_ms = max((float(r[0]) for r in obs_rows() if r[1] == "playing" and "Foreign" in r[2]), default=0.0)
    f_len, f_sec = dur(FOREIGN), max((int(r[3]) for r in playing() if "Foreign" in r[2]), default=0)
    rep(f_ms > 0 and f_sec >= int(f_len * 0.9e6), "6: чужой файл играет до конца, его не прерывают",
        "%.1f с из %.1f" % (f_sec / 1e6, f_len))
    # после чужого файла автоплейлист сам не включается: 9 с (не меньше четырёх
    # шагов движка) ничего нашего не играет
    time.sleep(9)
    rep(f_ms > 0 and not [r for r in obs_rows() if float(r[0]) > f_ms and r[1] == "playing" and "Foreign" not in r[2]],
        "6: после чужого файла автоплейлист сам не включается")
    # снова запустить — командой из окна настроек
    first6 = last_first()
    open(RELOAD, "wb").write(b"rebuild\r\n")
    rep(wait_rebuild(first6, 90), "6: команда «пересобрать сейчас» запускает автоплейлист, разметка завершена")
    rep(all(rg_tags(os.path.join(CLIPS, "E%d.mp4" % i)) is not None for i in range(6, 9)), "6: все 3 файла с тегами")

    # ------------------------------------------------ 7) путь к папке в cfg — с прямыми чертами
    # VLC не строит адрес файла, если в пути есть «/» и кириллица (папка
    # «Папка клипов»): движок приводит путь к виду Windows сам
    first7 = last_first()
    log_before = os.path.getsize(logf) if os.path.exists(logf) else 0
    cfg_path = os.path.join(iso["prof"], "mvmix.cfg")
    with open(cfg_path, encoding="utf-8") as fh:
        cfg_text = fh.read()
    with open(cfg_path, "w", encoding="utf-8") as fh:
        fh.write(cfg_text.replace("folder=" + CLIPS, "folder=" + CLIPS.replace("\\", "/")))
    rep(wait_rebuild(first7, 20), "7: путь к папке с прямыми чертами: смена настроек пересобрала плейлист")
    rep(wait_total(13, 20), "7: в плейлисте все 13 файлов", "размеры: %s" % playlist_totals())
    mark7 = max((float(r[0]) for r in obs_rows()), default=0.0)
    time.sleep(3)
    rep(bool([r for r in playing() if float(r[0]) > mark7 and "Foreign" not in r[2]]),
        "7: клипы из папки с таким путём играют")
    with open(logf, "rb") as fh:
        fh.seek(log_before)
        tail = fh.read().decode("utf-8", "replace")
    rep("should be a string" not in tail, "7: VLC не отверг ни один адрес файла")

    # ------------------------------------------------ 8) MPEG-TS под видом MP4
    # транспортный поток с именем .mp4: при пересборке переконтейнируется в
    # настоящий MP4 (оригинал — байт-в-байт в папку <папка клипов>_TS_оригиналы),
    # затем размечается как обычный клип; негодный файл остаётся нетронутым
    ORIGS = CLIPS + "_TS_оригиналы"
    TSNAME = "TS Clip [тест].mp4"
    ts_src = os.path.join(SRC, "ts_src.mp4")
    # эталонный транспортный поток — из тестовой картинки и тона: фрагмент
    # реального клипа может быть нарезан не с ключевого кадра, такой поток
    # ffmpeg читает с ошибками, и сценарий его справедливо отклоняет
    r = run([FFM, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=25", "-f", "lavfi",
             "-i", "sine=frequency=440:sample_rate=44100", "-t", "6", "-c:v", "libx264", "-preset", "ultrafast",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-f", "mpegts", ts_src])
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr.decode("utf-8", "replace")[-300:]
    ts_bytes = open(ts_src, "rb").read()

    def wait_new_result(want, prev_mt, timeout):
        """новая запись в файле результата (mtime изменился) с текстом want"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            tick()
            mt, text = result_state()
            if mt != prev_mt and want in text:
                return mt
            time.sleep(0.25)
        return None

    shutil.copyfile(ts_src, os.path.join(CLIPS, TSNAME))
    open(RELOAD, "wb").write(b"rebuild\r\n")
    mt8 = wait_new_result("завершено: размечено 1, ошибок 0 (из 1)", result_state()[0], 90)
    rep(mt8 is not None, "8: MPEG-TS под видом MP4 переконтейнирован и размечен при пересборке",
        result_state()[1].strip())
    m8, m_src = measure(os.path.join(CLIPS, TSNAME)), measure(ts_src)
    ok, tg = tag_ok(TSNAME, round(-16 - m8[0], 2), round(10 ** ((m8[1] + 1) / 20), 6))
    rep(ok, f"8: теги результата = независимому замеру: gain={tg and tg[0]}, peak={tg and tg[1]}")
    rep(abs(m_src[0] - m8[0]) < 0.5, "8: переконтейнированный клип звучит как исходник (громкость %.2f против %.2f LUFS)"
        % (m_src[0], m8[0]))
    keep = os.path.join(ORIGS, TSNAME)
    rep(os.path.exists(keep) and open(keep, "rb").read() == ts_bytes, "8: оригинал байт-в-байт в папке _TS_оригиналы")
    rep(not any(n.endswith(".mvmix.part") for n in os.listdir(CLIPS)), "8: временного .part не осталось")
    with open(os.path.join(iso["prof"], "mvmix.log"), "rb") as fh:
        log8 = fh.read().decode("utf-8-sig", errors="replace")
    rep(("переконтейнирован MPEG-TS → MP4: TS Clip [тест] — оригинал: " + keep) in log8,
        "8: журнал: строка о переконтейнировании с путём оригинала")
    rep(("переконтейнируются в MP4: 1 файл(ов), оригиналы — в " + ORIGS) in log8,
        "8: журнал: до начала названа папка оригиналов")
    rep("размечен: TS Clip [тест] — " in log8, "8: журнал: «размечен» по переконтейнированному клипу")
    rep(wait_total(14, 30), "8: в плейлисте 14 файлов", "размеры: %s" % playlist_totals())

    BADTS = "Bad TS.mp4"                    # байты синхронизации есть, потока нет
    bad = bytearray(b"\x47" + os.urandom(60000))
    bad[188] = bad[376] = 0x47
    open(os.path.join(CLIPS, BADTS), "wb").write(bad)
    open(RELOAD, "wb").write(b"rebuild\r\n")
    mt9 = wait_new_result("ошибок 1 (из 1)", mt8, 90)
    rep(mt9 is not None, "8: негодный файл — ошибка разметки: " + result_state()[1].strip())
    rep(open(os.path.join(CLIPS, BADTS), "rb").read() == bytes(bad), "8: негодный файл остался байт-в-байт")
    with open(os.path.join(iso["prof"], "mvmix.log"), "rb") as fh:
        log9 = fh.read().decode("utf-8-sig", errors="replace")
    rep(any("разметка: Bad TS — переконтейнирование MPEG-TS не удалось: " in ln and "[WARN] " in ln
            for ln in log9.splitlines()), "8: журнал: причина по негодному файлу")
except VlcDied as e:
    rep(False, str(e))
finally:
    if vlc.poll() is None:
        vlc.kill(); vlc.wait(timeout=10)
    time.sleep(1.0)
    vlciso.stop_workers(iso["env"], iso["prof"])
print("\n== " + ("РАЗМЕТКА ПРИ СБОРКЕ ПЛЕЙЛИСТА: ВСЁ ПРОЙДЕНО" if results and all(results) else "ЕСТЬ ПРОВАЛЫ (%d)" % results.count(False)) + " ==")
sys.exit(0 if results and all(results) else 1)
