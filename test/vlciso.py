# -*- coding: utf-8 -*-
# vlciso.py — изолированный профиль VLC для сквозных тестов MV Mix.
# Реальный профиль %APPDATA%\vlc не подменяется: движок и инструменты
# кладутся в тестовый каталог, который видит только тестовый процесс VLC.
#   каталог данных (VLC_DATA_PATH) — там lua\intf\mvmix.lua: копия движка
#       с одной изменённой функцией cfg_dir_path() → поддельный профиль;
#   APPDATA для дерева тестовых процессов — поддельный: движок собирает
#       пути cmd/VBS из %APPDATA%\vlc, и они совпадают с cfg_dir_path().
# Системное окно ошибки подавлено: сбой VLC виден по коду возврата,
# на рабочем столе ничего не появляется.
import ctypes, os, re, shutil, subprocess, sys

# другой vlc.exe — переменной окружения MV_TEST_VLC (проверка старых сборок 3.0.x)
VLC = os.environ.get("MV_TEST_VLC") or r"C:\Program Files\VideoLAN\VLC\vlc.exe"
FFM = r"D:\ffmpeg-dl\ffmpeg-9.1-essentials_build\bin\ffmpeg.exe"
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Тестовая копия движка носит другое имя скрипта: VLC ищет Lua-скрипты
# сначала в пользовательском каталоге профиля, и под именем mvmix загрузился
# бы реально установленный движок, а не тестовая копия.
ENGINE_INTF = "mvmix_t"

def suppress_error_ui():
    """SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX;
    наследуется дочерними процессами (VLC), поэтому сбой не показывает окно WER"""
    ctypes.windll.kernel32.SetErrorMode(0x8003)

def _hardlink_or_copy(src, dst):
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)

def make_profile(root, tag):
    """Готовит изолированный профиль в root. Возвращает dict:
    prof (поддельный %APPDATA%\\vlc), data (VLC_DATA_PATH), env (для Popen),
    intf (каталог lua\\intf тестовых скриптов), put_cfg(lines)"""
    appdata = os.path.join(root, "appdata")
    prof = os.path.join(appdata, "vlc")
    # каталог данных (тестовые Lua-скрипты): VLC не читает кириллицу в переменной
    # окружения VLC_DATA_PATH, поэтому при кириллическом root его задают отдельно
    # переменной MV_TEST_DATA (ASCII-путь); профиль (профиль = appdata) остаётся
    # с кириллицей — именно он в реальной жизни лежит в «C:\Users\Иван\…»
    data = os.environ.get("MV_TEST_DATA") or os.path.join(root, "data")
    intf = os.path.join(data, "lua", "intf")
    tools = os.path.join(prof, "mvmix")
    for d in (prof, intf, tools):
        os.makedirs(d, exist_ok=True)
    # движок: копия с перенаправленным каталогом профиля
    src = open(os.path.join(PROJECT, "mvmix.lua"), "rb").read().decode("utf-8")
    pat = re.compile(r"local function cfg_dir_path\(\)\r?\n.*?\r?\nend\r?\n", re.S)
    repl = ("local function cfg_dir_path()\r\n    return [[%s]]  -- тестовая копия: свой каталог\r\nend\r\n"
            % prof)
    out, n = pat.subn(lambda m: repl, src)
    if n != 1:
        raise RuntimeError("не удалось перенаправить cfg_dir_path в тестовой копии движка (замен: %d)" % n)
    open(os.path.join(intf, ENGINE_INTF + ".lua"), "wb").write(out.encode("utf-8"))
    # инструменты разметки
    shutil.copyfile(os.path.join(PROJECT, "mvmix_tag.ps1"), os.path.join(tools, "mvmix_tag.ps1"))
    shutil.copyfile(os.path.join(PROJECT, "mvmix_remux.ps1"), os.path.join(tools, "mvmix_remux.ps1"))
    _hardlink_or_copy(FFM, os.path.join(tools, "ffmpeg.exe"))
    env = dict(os.environ)
    env["APPDATA"] = appdata
    env["VLC_DATA_PATH"] = data

    def put_cfg(lines):
        with open(os.path.join(prof, "mvmix.cfg"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    return {"prof": prof, "data": data, "env": env, "intf": intf,
            "job": os.path.join(prof, "mvmix_tag.job"),
            "result": os.path.join(prof, "mvmix_tag_result.txt"),
            "work": os.path.join(prof, "mvmix_work"), "put_cfg": put_cfg}

def launch(args, env, **kw):
    """Запуск VLC теста: движок — ТОЛЬКО тестовая копия (luaintf из командной
    строки полностью заменяет настроенный в vlcrc), stdout/stderr — в никуда.
    --qt-continue=0 передаёт и сценарий ярлыка (mvmix_launch.ps1): целую
    переменную из Lua создать нельзя"""
    args = ["--qt-continue=0", *args]
    if not any(a.startswith("--extraintf") for a in args):
        args = ["--extraintf=", *args]        # не грузить реально установленный движок
    return subprocess.Popen([VLC, *args], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)

OBSERVER_LUA = r'''
local OUT = [[%(out)s]]
local last = 0
pcall(function()
  while true do
    local now = vlc.misc.mdate()
    if now - last >= 150000 then
      last = now
      local st = tostring(vlc.playlist.status())
      local cur = vlc.playlist.current()
      local first, total, path = 0, 0, ""
      local ok, pl = pcall(vlc.playlist.get, "playlist", false)
      if ok and pl and pl.children then
        total = #pl.children
        if pl.children[1] then first = pl.children[1].id end
        for _, it in ipairs(pl.children) do if it.id == cur then path = tostring(it.path) end end
      end
      local inp = vlc.object.input()
      local tt = inp and select(2, pcall(vlc.var.get, inp, "time")) or 0
      -- OUT лежит в ASCII-каталоге теста; стандартный io.open добавляет строки
      -- (vlc.io.open в режиме "a" перезаписывает файл — остаётся одна строка)
      local f = io.open(OUT, "a")
      if f then
        f:write(string.format("%%.0f\t%%s\t%%s\t%%d\t%%d\t%%d\n", now / 1000, st, path, tt or 0, first, total))
        f:close()
      end
    end
    vlc.misc.mwait(vlc.misc.mdate() + 20000)
  end
end)
'''

def write_observer(intf_dir, out_tsv):
    """наблюдающий intf-скрипт: каждые 150 мс пишет строку
    (мс, статус, путь текущего элемента, время клипа мкс, id первого, размер)"""
    out_tsv = os.path.abspath(out_tsv)
    os.makedirs(os.path.dirname(out_tsv), exist_ok=True)
    open(out_tsv, "wb").close()
    with open(os.path.join(intf_dir, "mvmix_obs.lua"), "w", encoding="utf-8") as f:
        f.write(OBSERVER_LUA % {"out": out_tsv})

def stop_workers(env, marker):
    """завершить рабочие процессы разметки ТЕСТА (в командной строке есть
    путь marker — каталог тестового профиля); чужие не трогаются"""
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { "
                    "$_.CommandLine -like '*" + marker.replace("'", "''") + "*mvmix_tag.ps1*' } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                   capture_output=True, env=env)

def kit_dir():
    r"""папка комплекта для проверок установщика и сценария запуска:
    MV_TEST_KIT (черновой комплект test\kit_tmp — см. mk_kit_tmp.py), иначе
    собранный MV-Mix-1.0.2"""
    return os.environ.get("MV_TEST_KIT") or os.path.join(PROJECT, "MV-Mix-1.0.2")

# Подставной vlc.exe для проверки сценария запуска (mvmix_launch.ps1):
# записывает полученную переменную окружения и аргументы в stub_out.txt рядом
# с собой. Настоящий VLC запускает ТОЛЬКО при обеих переменных: MV_STUB_REAL
# (путь настоящего vlc.exe) и MV_STUB_INTF (имя тестового скрипта) — и с СВОИМ
# параметром --extraintf luaintf{intf=<имя>}, а не с аргументами сценария:
# VLC ищет скрипты сначала в lua\intf профиля, и с именем mvmix загрузился бы
# реально установленный движок (он размечает настоящие клипы). Так проверяется
# цепочка сценарий → окружение → VLC → скрипт из каталога данных, без окна и
# звука (interface dummy). PID запущенного VLC — в child.pid, журнал VLC — в
# chain.log, stub_done.txt появляется, когда VLC закрылся
CSC = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Microsoft.NET",
                   "Framework64", "v4.0.30319", "csc.exe")
STUB_CS = r'''
using System; using System.Diagnostics; using System.IO; using System.Reflection;
[assembly: AssemblyVersion("3.0.24.0")]
[assembly: AssemblyFileVersion("3.0.24.0")]
static class P {
  static int Main(string[] a) {
    string dir = AppDomain.CurrentDomain.BaseDirectory;
    File.WriteAllLines(Path.Combine(dir, "stub_out.txt"), new[] {
      "VLC_DATA_PATH=" + Environment.GetEnvironmentVariable("VLC_DATA_PATH"),
      "ARGS=" + string.Join("|", a) });
    string real = Environment.GetEnvironmentVariable("MV_STUB_REAL");
    string intf = Environment.GetEnvironmentVariable("MV_STUB_INTF");
    if (string.IsNullOrEmpty(real) || string.IsNullOrEmpty(intf)) { File.WriteAllText(Path.Combine(dir, "stub_done.txt"), "ok"); return 0; }
    ProcessStartInfo psi = new ProcessStartInfo(real);
    psi.Arguments = "-I dummy --no-video --aout=dummy --no-loop --verbose=2 --file-logging --logfile=\""
        + Path.Combine(dir, "chain.log") + "\" --qt-continue=0 --extraintf luaintf{intf=" + intf + "}";
    psi.UseShellExecute = false; psi.CreateNoWindow = true;
    Process p = Process.Start(psi);
    File.WriteAllText(Path.Combine(dir, "child.pid"), p.Id.ToString());
    p.WaitForExit();
    File.WriteAllText(Path.Combine(dir, "stub_done.txt"), "ok");
    return 0;
  }
}
'''

def build_stub(name="vlc"):
    r"""собирает подставной vlc.exe в test\stub_tmp\<name>; возвращает его каталог"""
    assert os.path.exists(CSC), "нет csc.exe: " + CSC
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stub_tmp", name)
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    src = os.path.join(d, "stub.cs")
    with open(src, "w") as f: f.write(STUB_CS)
    r = subprocess.run([CSC, "-nologo", "-target:winexe", "-out:" + os.path.join(d, "vlc.exe"), src],
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0 and os.path.exists(os.path.join(d, "vlc.exe")), (r.stdout + r.stderr).decode("utf-8", "replace")
    return d

def stub_values(d):
    """что подставной vlc.exe получил: словарь из stub_out.txt (пустой, если файла нет)"""
    out = {}
    p = os.path.join(d, "stub_out.txt")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8", errors="replace").read().splitlines():
            if "=" in line:
                k, v = line.split("=", 1); out[k] = v
    return out

def read_text(path):
    return open(path, encoding="utf-8", errors="replace").read() if os.path.exists(path) else ""

def kill_pid(pid):
    """снять СВОЙ процесс по PID (не по имени!)"""
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, stdin=subprocess.DEVNULL, timeout=30)

def run_ps(script, *args, env=None, timeout=300):
    """powershell -NoProfile -ExecutionPolicy Bypass -File <script> <args>: (код, вывод)"""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, *args],
                       capture_output=True, stdin=subprocess.DEVNULL, env=env, timeout=timeout)
    return r.returncode, (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).strip()
