--[[
================================================================
 MV Mix — окно настроек (расширение VLC: пункт «MV Mix» в меню «Вид»)
 Версия 1.0.2
================================================================
 Фоновый движок — скрипт mvmix.lua (mvmix\data\lua\intf): строит плейлист,
 следит за концом прохода и при каждой сборке/пересборке размечает
 файлы с пустыми метаданными громкости. Это окно лишь читает и
 записывает %APPDATA%\vlc\mvmix.cfg и оставляет движку команду
 «пересобрать» — движок подхватывает её сам в течение нескольких
 секунд, перезапускать VLC не нужно.

 Здесь же — простая диагностика: не остался ли в настройках VLC автозапуск
 от старой версии, на месте ли движок, сценарий запуска и инструменты
 разметки (пригодится после обновления VLC, если оно сбросит настройки).

 Автоплейлист запускается ярлыком «MV Mix»; обычный VLC это окно не трогает
 и даже не показывает: само окно и движок лежат в каталоге данных
 MV Mix (mvmix\data), который VLC видит только при запуске ярлыком.

 Рассчитан на VLC 3.0.24 или новее (в рамках 3.x), Windows 10/11.
================================================================
]]

----------------------------------------------------------------------
-- Чистая логика (доступна для тестов через MVMIX_TEST)
----------------------------------------------------------------------
local M = {}

local VERSION     = "1.0.2"
local CFG_NAME    = "mvmix.cfg"
local RELOAD_NAME = "mvmix.reload"     -- команда движку: пересобрать плейлист
local TOOL_SUBDIR = "mvmix"            -- %APPDATA%\vlc\mvmix\ (ffmpeg.exe, mvmix_tag.ps1, mvmix_launch.ps1, data\)
local DATA_SUBDIR  = "data"            -- %APPDATA%\vlc\mvmix\data\ — движок и это окно (видит только VLC, запущенный ярлыком)
local LAUNCHER_NAME = "mvmix_launch.ps1"   -- сценарий, на который ведёт ярлык «MV Mix»
local RESULT_NAME = "mvmix_tag_result.txt"

local DEFAULTS = {
    folder            = "",   -- пусто = первый запуск: движок спросит диалогом
    window            = 10,
    poll              = 5,
    recursive         = false,
    folder_sync       = false,
    hide_track_title  = true,
    fixed_video_window = true,
    restart_on_stop   = true,
    -- громкость
    target_lufs       = -16,   -- целевая громкость при разметке
}

-- Ключи прежних версий: движок их больше читает, окно при сохранении убирает
local RETIRED = { takeover = true }

-- Цели громкости для списка в окне
local TARGETS = { -14, -16, -18 }
-- соответствие id списка -> LUFS (заполняется при открытии окна)
local target_by_id = {}

local function trim(s)
    return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end
M.trim = trim

local function bool_val(v, def)
    if v == nil then return def end
    v = tostring(v):lower()
    if v == "yes" or v == "true" or v == "1" or v == "on" then return true end
    if v == "no" or v == "false" or v == "0" or v == "off" then return false end
    return def
end

local function num_val(v, def, lo, hi)
    local n = tonumber(v)
    if not n then n = def end
    if lo and n < lo then n = lo end
    if hi and n > hi then n = hi end
    return n
end

-- Парсинг текста конфига в таблицу (значения по умолчанию + найденное).
-- Ключи с подчёркиваниями: [%w_] — в Lua %w не включает "_".
local function parse_cfg(text)
    local t = {}
    for k, v in pairs(DEFAULTS) do t[k] = v end
    text = (text or ""):gsub("^\239\187\191", "") -- UTF-8 BOM
    for line in text:gmatch("[^\r\n]+") do
        line = trim((line:gsub("#.*$", "")))
        local k, v = line:match("^([%w_]+)%s*=%s*(.-)%s*$")
        if k and v and v ~= "" then
            t[k] = v
        end
    end
    t.window = math.max(2, math.floor(tonumber(t.window) or DEFAULTS.window))
    t.poll = math.max(2, math.floor(tonumber(t.poll) or DEFAULTS.poll))
    t.recursive = bool_val(t.recursive, DEFAULTS.recursive)
    t.folder_sync = bool_val(t.folder_sync, DEFAULTS.folder_sync)
    t.hide_track_title = bool_val(t.hide_track_title, DEFAULTS.hide_track_title)
    t.fixed_video_window = bool_val(t.fixed_video_window, DEFAULTS.fixed_video_window)
    t.restart_on_stop = bool_val(t.restart_on_stop, DEFAULTS.restart_on_stop)
    t.target_lufs = num_val(t.target_lufs, DEFAULTS.target_lufs, -30, -8)
    return t
end
M.parse_cfg = parse_cfg

-- Пояснения к ключам — те же, что в файле, который движок создаёт при первом
-- запуске (mvmix.lua, default_cfg_text). Раньше окно при «Сохранить» писало
-- файл без пояснений, и прочитать описание ключа было негде. Совпадение
-- обоих текстов проверяет test\check_tags.lua.
local CFG_HEAD = {
    "# MV Mix — настройки (кодировка UTF-8)",
    "# Править можно и здесь, и в окне: Вид → MV Mix (окно есть только в VLC,",
    "# запущенном ярлыком «MV Mix»; в обычном VLC пункта в меню нет).",
    "# Автоплейлист запускается ярлыком «MV Mix»; обычный VLC плагин",
    "# не трогает. Сторонний файл, открытый в окне MV Mix, играет до конца,",
    "# автоплейлист после него не включается: снова запустить — кнопкой",
    "# «Пересобрать плейлист сейчас» в окне настроек или заново ярлыком.",
}
local CFG_KEYS = { "folder", "window", "poll", "recursive", "folder_sync", "hide_track_title",
                   "fixed_video_window", "restart_on_stop" }
local CFG_BOOL = { recursive = true, folder_sync = true, hide_track_title = true,
                   fixed_video_window = true, restart_on_stop = true }
local CFG_NOTES = {
    folder = {
        "# Папка с музыкальными видео (пусто = спросить при запуске):",
    },
    window = {
        "# Минимальная дистанция между клипами одного исполнителя (файлов):",
    },
    poll = {
        "# Интервал проверки статуса воспроизведения (реакция на конец прохода), секунд:",
    },
    recursive = {
        "# Сканировать подпапки (в подпапке верхнего уровня ищется исполнитель):",
    },
    folder_sync = {
        "# Синхронизировать папку ВО ВРЕМЯ воспроизведения (удаление старых/добавление",
        "# новых файлов в непроигранной части). По умолчанию папка сканируется только",
        "# при запуске и при пересборке в конце прохода:",
    },
    hide_track_title = {
        "# Не показывать название трека поверх видео:",
    },
    fixed_video_window = {
        "# Не менять размер видеоокна между клипами разного разрешения",
        "# (переключение спокойнее: без скачков окна, картинка вписывается):",
    },
    restart_on_stop = {
        "# Пересобирать плейлист и продолжать при остановке/конце прохода:",
    },
    target_lufs = {
        "# Целевая громкость при разметке метаданных, LUFS",
        "# (−16 — как у большинства стриминговых сервисов; клипы тише поднимаются,",
        "# громче — опускаются, перегрузка пиков не допускается):",
    },
}

-- Сборка текста конфига из таблицы (отсутствующие ключи — из умолчаний).
-- Ключи, добавленные от руки и не известные окну, переносятся в конец файла;
-- ключи прежних версий (RETIRED) не переносятся.
local function build_cfg(t)
    local m = {}
    for k, v in pairs(DEFAULTS) do m[k] = v end
    for k, v in pairs(t) do m[k] = v end
    local function val(k, v)
        if CFG_BOOL[k] then return v and "yes" or "no" end
        if k == "target_lufs" then return (string.format("%g", v):gsub(",", ".")) end
        return tostring(v)
    end
    local lines = {}
    for _, c in ipairs(CFG_HEAD) do lines[#lines + 1] = c end
    local function add(k)
        for _, c in ipairs(CFG_NOTES[k] or {}) do lines[#lines + 1] = c end
        lines[#lines + 1] = k .. "=" .. val(k, m[k])
    end
    for _, k in ipairs(CFG_KEYS) do add(k) end
    lines[#lines + 1] = ""
    lines[#lines + 1] = "# --- Громкость ---"
    add("target_lufs")
    local extra = {}
    for k in pairs(m) do
        if DEFAULTS[k] == nil and not RETIRED[k] then extra[#extra + 1] = k end
    end
    table.sort(extra)
    if #extra > 0 then
        lines[#lines + 1] = "# Ключи, добавленные от руки (окно настроек их не показывает):"
        for _, k in ipairs(extra) do lines[#lines + 1] = k .. "=" .. tostring(m[k]) end
    end
    lines[#lines + 1] = ""
    return table.concat(lines, "\r\n")
end
M.build_cfg = build_cfg

----------------------------------------------------------------------
-- Работа с файлами: в расширении используем vlc.io — он принимает пути
-- в UTF-8 (стандартный io идёт через ANSI и ломает не-ASCII имена).
----------------------------------------------------------------------
local function uopen(path, mode)
    mode = mode or "rb"
    if type(vlc.io) == "table" and type(vlc.io.open) == "function" then
        local ok, st = pcall(vlc.io.open, path, mode)
        if ok and st then return st end
        return nil
    end
    local ok, st = pcall(io.open, path, mode)
    if ok and st then return st end
    return nil
end

local function read_text(path)
    local st = uopen(path, "rb")
    if not st then return nil end
    local okr, s = pcall(function() return st:read("*a") end)
    pcall(function() st:close() end)
    if okr then return s or "" end
    return nil
end
M.read_text = read_text

local function write_text(path, data)
    local st = uopen(path, "wb")
    if not st then return false end
    local okw = pcall(function() st:write(data) end)
    pcall(function() st:flush() end)
    pcall(function() st:close() end)
    return okw
end
M.write_text = write_text

local function file_exists(path)
    local st = uopen(path, "rb")
    if not st then return false end
    pcall(function() st:close() end)
    return true
end
M.file_exists = file_exists

local function data_dir()
    local ok, d = pcall(vlc.config.configdir)
    return (ok and type(d) == "string" and d ~= "" and d) or nil
end
M.data_dir = data_dir

----------------------------------------------------------------------
-- Журнал плагина — тот же файл, что ведёт движок: %APPDATA%\vlc\mvmix.log.
-- vlc.io.open не добавляет строки, поэтому файл читается и пишется целиком.
-- Окно пишет только свои события; ограничение размера держит движок.
-- Возвращает true, если строка записана. dir — только для тестов.
----------------------------------------------------------------------
local LOG_BOM = "\239\187\191"   -- UTF-8 BOM: Блокнот верно показывает кириллицу

local function log_text(level, msg, dir)
    dir = dir or data_dir()
    if not dir then return false end
    local path = dir .. "\\mvmix.log"
    local old = read_text(path) or ""
    if old:sub(1, 3) ~= LOG_BOM then old = LOG_BOM .. old end
    local t = os.date("*t") or {}
    local line = string.format("%04d-%02d-%02d %02d:%02d:%02d [%s] %s\r\n",
        t.year or 0, t.month or 0, t.day or 0, t.hour or 0, t.min or 0, t.sec or 0,
        level, (tostring(msg or ""):gsub("%c", " ")))
    return write_text(path, old .. line) == true
end
M.log_text = log_text

-- Чтение текущего конфига (путь можно передать для тестов)
local function read_cfg(path)
    path = path or ((data_dir() or ".") .. "\\" .. CFG_NAME)
    local text = read_text(path)
    if text == nil then
        -- конфига ещё нет (движок создаст при старте) — отдаём умолчания
        local t = {}
        for k, v in pairs(DEFAULTS) do t[k] = v end
        return t
    end
    return parse_cfg(text)
end
M.read_cfg = read_cfg

-- Запись конфига (путь можно передать для тестов)
local function write_cfg(t, path)
    path = path or ((data_dir() or ".") .. "\\" .. CFG_NAME)
    return write_text(path, build_cfg(t))
end
M.write_cfg = write_cfg

-- Команда движку: пересобрать плейлист сейчас (при пересборке размечаются
-- файлы с пустыми метаданными громкости)
local function set_reload_marker(path)
    path = path or ((data_dir() or ".") .. "\\" .. RELOAD_NAME)
    return write_text(path, "rebuild\r\n")
end
M.set_reload_marker = set_reload_marker

-- Текст последнего результата разметки (движок пишет его по окончании)
local function last_tag_result(path)
    path = path or ((data_dir() or ".") .. "\\" .. RESULT_NAME)
    local text = read_text(path)
    return text and trim(text) or nil
end
M.last_tag_result = last_tag_result

----------------------------------------------------------------------
-- Диагностика: не остался ли автозапуск от старой версии, всё ли на месте
-- для выравнивания громкости.
-- Возвращает список замечаний (пустой = всё в порядке).
----------------------------------------------------------------------
local function engine_version(dir)
    local text = read_text(dir .. "\\" .. TOOL_SUBDIR .. "\\" .. DATA_SUBDIR .. "\\lua\\intf\\mvmix.lua")
    return text and (text:match("Версия (%d+%.%d+%.%d+)")) or nil
end
M.engine_version = engine_version

-- Поддерживаемая версия VLC: 3.0.24 или новее в рамках 3.x — как в движке
-- и установщике
local VLC_MIN = "3.0.24"
M.VLC_MIN = VLC_MIN

-- true, если строка версии («3.0.24 Vetinari») из линии 3.x и не ниже VLC_MIN
local function vlc_version_supported(version)
    local a, b = tostring(version or ""):match("^3%.(%d+)%.(%d+)")
    if not a then return false end
    local ma, mb = VLC_MIN:match("^3%.(%d+)%.(%d+)")
    return (a + 0) * 1000 + (b + 0) >= (ma + 0) * 1000 + (mb + 0)
end
M.vlc_version_supported = vlc_version_supported

-- Активные (незакомментированные) строки нужных ключей vlcrc: key -> value
local function vlcrc_settings(dir, keys)
    local text = read_text(dir .. "\\vlcrc")
    local out = {}
    if not text then return out end
    for line in text:gmatch("[^\r\n]+") do
        local k, v = line:match("^(%a[%w%-]*)=(.*)$")
        for _, key in ipairs(keys) do
            if k == key then out[key] = trim(v) end
        end
    end
    return out
end
M.vlcrc_settings = vlcrc_settings

-- В настройках VLC остался автозапуск MV Mix от старой версии установщика:
-- либо extraintf=luaintf + lua-intf=mvmix, либо luaintf{intf=mvmix}
local function autostart_left(extr, lua)
    if not extr then return false end
    if extr:find("luaintf{%s*intf=%s*mvmix%s*}") then return true end
    for entry in extr:gmatch("[^:,]+") do
        if trim(entry) == "luaintf" and trim(lua or "") == "mvmix" then return true end
    end
    return false
end
M.autostart_left = autostart_left

local function tagging_tools_problem(base)
    base = base or data_dir()
    if not base then return "не определён каталог профиля VLC" end
    local dir = base .. "\\" .. TOOL_SUBDIR
    if not file_exists(dir .. "\\ffmpeg.exe") then
        return "не найден " .. dir .. "\\ffmpeg.exe (запустите install.bat из папки MV Mix)"
    end
    if not file_exists(dir .. "\\mvmix_tag.ps1") then
        return "не найден " .. dir .. "\\mvmix_tag.ps1 (запустите install.bat из папки MV Mix)"
    end
    return nil
end
M.tagging_tools_problem = tagging_tools_problem

local function health_problems(base)
    base = base or data_dir()
    if not base then return { "не определён каталог профиля VLC" } end
    local problems = {}
    local running = select(2, pcall(vlc.misc.version))
    if not vlc_version_supported(running) then
        problems[#problems + 1] = "нужен VLC " .. VLC_MIN .. " или новее (в рамках 3.x), а этот VLC — "
            .. tostring(running)
    end
    -- Установщик в vlcrc ничего не пишет: плейлист запускается ярлыком,
    -- а настройки сеанса применяет движок. Остаток автозапуска в vlcrc —
    -- след старой версии: с ним обычный VLC снова запускает плейлист
    local s = vlcrc_settings(base, { "extraintf", "lua-intf" })
    if autostart_left(s.extraintf, s["lua-intf"]) then
        problems[#problems + 1] = "в настройках VLC остался автозапуск MV Mix от старой версии "
            .. "(обычный VLC будет запускать плейлист) — запустите install.bat из папки MV Mix"
    end
    local ev = engine_version(base)
    if not ev then
        problems[#problems + 1] = "движок MV Mix не найден в профиле VLC (" .. base .. "\\" .. TOOL_SUBDIR
            .. "\\" .. DATA_SUBDIR .. ") — запустите install.bat из папки MV Mix"
    elseif ev ~= VERSION then
        problems[#problems + 1] = string.format("движок в профиле версии %s, окно настроек — %s", ev, VERSION)
    end
    -- Ярлык «MV Mix» ведёт на сценарий запуска: без него VLC не увидит ни движок,
    -- ни это окно
    if not file_exists(base .. "\\" .. TOOL_SUBDIR .. "\\" .. LAUNCHER_NAME) then
        problems[#problems + 1] = "не найден сценарий запуска " .. base .. "\\" .. TOOL_SUBDIR .. "\\" .. LAUNCHER_NAME
            .. " — ярлык «MV Mix» не запустит плейлист (запустите install.bat из папки MV Mix)"
    end
    -- Файлы прежних версий, лежавшие в папках самого VLC: с ними обычный VLC
    -- показывает пункт «Вид → MV Mix» и может запустить движок
    local old = { "lua\\intf\\mvmix.lua", "lua\\extensions\\mvmix_ui.lua" }
    local left = {}
    for _, rel in ipairs(old) do
        if file_exists(base .. "\\" .. rel) then left[#left + 1] = rel end
    end
    if #left > 0 then
        problems[#problems + 1] = "в папке VLC остались файлы MV Mix прежней версии (" .. table.concat(left, ", ")
            .. ") — обычный VLC покажет пункт «Вид → MV Mix»; запустите install.bat из папки MV Mix"
    end
    local tp = tagging_tools_problem(base)
    if tp then
        problems[#problems + 1] = "разметка громкости недоступна: " .. tp
    end
    return problems
end
M.health_problems = health_problems

----------------------------------------------------------------------
-- Список видеофайлов папки (те же расширения и правила, что у движка)
----------------------------------------------------------------------
local VIDEO_EXT = {
    mp4 = true, mkv = true, avi = true, flv = true, webm = true,
    mov = true, wmv = true, mpg = true, mpeg = true, m4v = true,
    ts = true, mts = true, m2ts = true, ogv = true, ["3gp"] = true, mpg4 = true,
}
local function is_video(name)
    local ext = name:match("%.([^%.]+)$")
    return ext ~= nil and VIDEO_EXT[ext:lower()] == true
end
M.is_video = is_video

-- Форматы, в которые движок умеет записать метаданные громкости
-- (структура MP4/QuickTime); прочие видео играют без выравнивания
local TAGGABLE_EXT = { mp4 = true, m4v = true, mov = true }
local function is_taggable(path)
    local ext = tostring(path or ""):match("%.([^%.\\/:]+)$")
    return ext ~= nil and TAGGABLE_EXT[ext:lower()] == true
end
M.is_taggable = is_taggable

local function is_dir(path)
    local ok, t = pcall(vlc.io.readdir, path)
    return ok and type(t) == "table"
end

-- Полные пути видеофайлов; nil, если папка недоступна.
-- Хвостовые слэши папки отбрасываются (как в движке): «D:\Clips\» и
-- «D:\Clips» дают одинаковые пути.
local function list_videos(folder, recursive)
    folder = trim(folder or ""):gsub("[\\/]+$", "")
    if folder == "" then return {} end
    local ok, names = pcall(vlc.io.readdir, folder)
    if not ok or type(names) ~= "table" then return nil end
    local out = {}
    for _, n in pairs(names) do
        local full = folder .. "\\" .. n
        if is_video(n) then
            out[#out + 1] = full
        elseif recursive and n ~= "." and n ~= ".." and is_dir(full) then
            local sub = list_videos(full, recursive)
            if sub then
                for _, p in ipairs(sub) do out[#out + 1] = p end
            end
        end
    end
    table.sort(out)
    return out
end
M.list_videos = list_videos

local function count_videos(folder)
    local list = list_videos(folder, false)
    if not list then return nil end
    return #list
end
M.count_videos = count_videos

----------------------------------------------------------------------
-- Метаданные громкости (ReplayGain) в MP4 — чтение.
-- VLC читает их из iTunes-схемы: атомы «----» внутри moov/udta/meta/ilst.
-- (Так пишет движок; теги ffmpeg в схеме mdta VLC не видит.)
----------------------------------------------------------------------
local function rd32(s, i)
    local a, b, c, d = s:byte(i, i + 3)
    if not d then return nil end
    return a * 16777216 + b * 65536 + c * 256 + d
end

-- Дочерние коробки диапазона [s, e] строки buf: { off, size, hdr, type }
local function child_boxes(buf, s, e)
    local out, p = {}, s
    while p + 7 <= e do
        local size = rd32(buf, p)
        if not size then break end
        local typ, hdr = buf:sub(p + 4, p + 7), 8
        if size == 1 then
            if p + 15 > e or rd32(buf, p + 8) ~= 0 then break end
            size, hdr = rd32(buf, p + 12), 16
        elseif size == 0 then
            size = e - p + 1
        end
        if size < hdr or p + size - 1 > e then break end
        out[#out + 1] = { off = p, size = size, hdr = hdr, type = typ }
        p = p + size
    end
    return out
end

local function parse_rg_from_moov(moov)
    for _, b in ipairs(child_boxes(moov, 1, #moov)) do
        if b.type == "udta" then
            for _, m in ipairs(child_boxes(moov, b.off + b.hdr, b.off + b.size - 1)) do
                if m.type == "meta" then
                    for _, il in ipairs(child_boxes(moov, m.off + m.hdr + 4, m.off + m.size - 1)) do
                        if il.type == "ilst" then
                            local tags = {}
                            for _, a in ipairs(child_boxes(moov, il.off + il.hdr, il.off + il.size - 1)) do
                                if a.type == "----" then
                                    local name, value
                                    for _, sb in ipairs(child_boxes(moov, a.off + a.hdr, a.off + a.size - 1)) do
                                        if sb.type == "name" and sb.size > sb.hdr + 4 then
                                            name = moov:sub(sb.off + sb.hdr + 4, sb.off + sb.size - 1)
                                        elseif sb.type == "data" and sb.size > sb.hdr + 8 then
                                            value = moov:sub(sb.off + sb.hdr + 8, sb.off + sb.size - 1)
                                        end
                                    end
                                    if name and value and value ~= "" then tags[name:upper()] = value end
                                end
                            end
                            local g = tonumber((tostring(tags.REPLAYGAIN_TRACK_GAIN or tags.REPLAYGAIN_ALBUM_GAIN or "")
                                :match("^%s*([%+%-]?%d+%.?%d*)")))
                            if not g then return nil end
                            return { gain_db = g }
                        end
                    end
                end
            end
        end
    end
    return nil
end

-- Теги громкости файла: { gain_db } | nil (нет тегов / не MP4)
local function read_rg_tags(path)
    local st = uopen(path, "rb")
    if not st then return nil end
    local payload
    local pos = 0
    for _ = 1, 128 do                      -- не более 128 верхнеуровневых коробок
        local okr, h = pcall(function() return st:read(8) end)
        if not okr or not h or #h < 8 then break end
        local size, hdr, typ = rd32(h, 1), 8, h:sub(5, 8)
        if size == 1 then
            local okb, big = pcall(function() return st:read(8) end)
            if not okb or not big or #big < 8 or rd32(big, 1) ~= 0 then break end
            size, hdr = rd32(big, 5), 16
        end
        if typ == "moov" then
            if size == 0 then
                local oks, s = pcall(function() return st:read("*a") end)
                payload = (oks and s) or ""
            elseif size >= hdr then
                local want = size - hdr
                local oks, s = pcall(function() return st:read(want) end)
                if oks and s and #s == want then payload = s end
            end
            break
        end
        if size == 0 or size < hdr then break end
        local okk, newpos = pcall(function() return st:seek("set", pos + size) end)
        if not okk or newpos ~= pos + size then break end
        pos = pos + size
    end
    pcall(function() st:close() end)
    if not payload or payload == "" then return nil end
    local okp, tags = pcall(parse_rg_from_moov, payload)
    if okp and tags then return tags end
    return nil
end
M.read_rg_tags = read_rg_tags

-- Разделить список файлов: с метаданными громкости, без них и те,
-- что разметить нельзя (не MP4/M4V/MOV — теги пишутся только в них)
local function split_by_tags(paths)
    local tagged, untagged, others = {}, {}, {}
    for _, p in ipairs(paths or {}) do
        if not is_taggable(p) then
            others[#others + 1] = p
        elseif read_rg_tags(p) then
            tagged[#tagged + 1] = p
        else
            untagged[#untagged + 1] = p
        end
    end
    return tagged, untagged, others
end
M.split_by_tags = split_by_tags

----------------------------------------------------------------------
-- Диалог (контекст расширения)
----------------------------------------------------------------------
local dlg
local w_folder, w_window, w_sync, w_hide, w_fixed, w_target, w_tagstat, w_status

local function refresh_tag_status()
    if not w_tagstat then return end
    local folder = trim(w_folder:get_text() or "")
    local list = list_videos(folder, read_cfg().recursive)
    if folder == "" then
        w_tagstat:set_text("Громкость клипов: папка не указана.")
    elseif not list then
        w_tagstat:set_text("Громкость клипов: папка недоступна.")
    elseif #list == 0 then
        w_tagstat:set_text("Громкость клипов: в папке нет видео.")
    else
        local tagged, untagged, others = split_by_tags(list)
        local total = #tagged + #untagged
        local text
        if total == 0 then
            text = "Громкость клипов: выравнивание недоступно (нет файлов MP4/M4V/MOV)."
        elseif #untagged == 0 then
            text = string.format("Громкость клипов: размечено всё (%d).", total)
        else
            text = string.format("Громкость клипов: размечено %d из %d — остальные будут размечены при пересборке плейлиста.",
                #tagged, total)
        end
        if #others > 0 then
            text = text .. string.format(" Ещё %d файл(ов) другого формата — без выравнивания.", #others)
        end
        w_tagstat:set_text(text)
    end
end

local function update_status(msg)
    if not w_status then return end
    local n = count_videos(trim(w_folder:get_text() or ""))
    local where = (msg and msg ~= "") and msg or "Сохранено."
    if n == nil then
        w_status:set_text(where .. " Папка сейчас недоступна.")
    else
        w_status:set_text(string.format("%s Видеофайлов в папке: %d.", where, n))
    end
    pcall(function() dlg:update() end)
end

-- Сохраняет настройки; возвращает папку (строку) | nil
local function do_save(rebuild_now, quiet)
    local t = read_cfg() -- сохраняем и не-UI ключи (poll и т.д.)
    local folder = trim(w_folder:get_text() or "")
    if folder == "" then
        w_status:set_text("Укажите папку с клипами!")
        pcall(function() dlg:update() end)
        return nil
    end
    local old_target = tonumber(t.target_lufs)
    t.folder = folder
    local id, txt = w_window:get_value()
    t.window = math.max(2, math.floor(tonumber(id) or tonumber(txt) or 10))
    t.folder_sync = w_sync:get_checked()
    t.hide_track_title = w_hide:get_checked()
    t.fixed_video_window = w_fixed:get_checked()
    local tid = w_target:get_value()
    t.target_lufs = target_by_id[tid] or t.target_lufs

    if not write_cfg(t) then
        w_status:set_text("Не удалось записать конфиг!")
        pcall(log_text, "ERROR", "окно настроек: не удалось записать mvmix.cfg")
        pcall(function() dlg:update() end)
        return nil
    end
    if rebuild_now then set_reload_marker() end
    pcall(log_text, "INFO", string.format(
        "настройки сохранены (окно): папка=%s, окно=%d, синхронизация=%s, цель=%s LUFS%s",
        folder, t.window, t.folder_sync and "вкл" or "выкл", tostring(t.target_lufs),
        rebuild_now and "; команда: пересобрать плейлист сейчас" or ""))
    if not quiet then
        local msg
        if rebuild_now then
            msg = "Сохранено. Плейлист пересоберётся: файлы без метаданных громкости будут размечены (окно прогресса)."
        else
            msg = "Сохранено. Изменения подхватятся автоматически (до нескольких секунд)."
        end
        -- цель меняется только для будущих разметок: уже размеченные файлы
        -- не переводятся
        if old_target and tonumber(t.target_lufs) and old_target ~= tonumber(t.target_lufs) then
            msg = msg .. " Новая цель громкости применяется к файлам без метаданных."
        end
        update_status(msg)
    end
    return folder
end

function click_save()          do_save(false) end
function click_save_rebuild()  do_save(true)  end

function descriptor()
    return {
        title        = "MV Mix — настройки",
        shortdesc    = "MV Mix",
        author       = "PlayListVLS",
        version      = VERSION,
        description  = "Автоплейлист музыкальных клипов: папка, правило «один исполнитель на N файлов», выравнивание громкости",
        capabilities = {},
    }
end

function activate()
    dlg = vlc.dialog("MV Mix — настройки")
    local c = read_cfg()

    dlg:add_label("Папка с видеоклипами:", 1, 1, 1, 1)
    w_folder = dlg:add_text_input(tostring(c.folder or DEFAULTS.folder), 2, 1, 2, 1)

    dlg:add_label("Один исполнитель не чаще 1 раза в N файлов:", 1, 2, 1, 1)
    w_window = dlg:add_dropdown(2, 2, 1, 1)
    -- первое добавленное значение выбирается автоматически,
    -- поэтому первым добавляем текущее
    local cur = tonumber(c.window) or 10
    w_window:add_value(tostring(cur), cur)
    for _, n in ipairs({ 5, 10, 15, 20, 25, 30 }) do
        if n ~= cur then w_window:add_value(tostring(n), n) end
    end

    w_sync   = dlg:add_check_box("Синхронизировать папку во время воспроизведения",
                                 c.folder_sync == true, 1, 3, 3, 1)
    w_hide   = dlg:add_check_box("Скрывать название трека поверх видео",
                                 c.hide_track_title ~= false, 1, 4, 3, 1)
    w_fixed  = dlg:add_check_box("Фиксированный размер окна видео",
                                 c.fixed_video_window ~= false, 1, 5, 3, 1)

    dlg:add_label("Цель громкости при разметке (LUFS):", 1, 6, 1, 1)
    w_target = dlg:add_dropdown(2, 6, 1, 1)
    do
        local cur_t = tonumber(c.target_lufs) or -16
        target_by_id = { [1] = cur_t }
        w_target:add_value(tostring(cur_t), 1)
        local nid = 2
        for _, lufs in ipairs(TARGETS) do
            if lufs ~= cur_t then
                target_by_id[nid] = lufs
                w_target:add_value(tostring(lufs), nid)
                nid = nid + 1
            end
        end
    end

    w_tagstat = dlg:add_label("Громкость клипов: …", 1, 7, 3, 1)

    dlg:add_button("Сохранить", click_save, 1, 8, 1, 1)
    dlg:add_button("Пересобрать плейлист сейчас", click_save_rebuild, 2, 8, 2, 1)

    -- диагностика: показываем только если есть замечания
    local problems = health_problems()
    local health = (#problems == 0) and "" or (" Состояние: " .. table.concat(problems, "; ") .. ".")
    local last = last_tag_result()
    dlg:add_label("Запуск автоплейлиста — ярлык «MV Mix»; обычный VLC плагин не трогает.", 1, 9, 3, 1)
    w_status = dlg:add_label("…", 1, 10, 3, 1)
    pcall(function() dlg:update() end)
    update_status((last and ("Последняя разметка: " .. last .. ".") or "") .. health)
    refresh_tag_status()
end

function close()
    -- X окна: корректно деактивируем, чтобы пункт меню открывался снова
    vlc.deactivate()
end

function deactivate()
    if dlg then pcall(function() dlg:delete() end) end
    dlg = nil
end

----------------------------------------------------------------------
-- Тестовый режим
----------------------------------------------------------------------
if MVMIX_TEST then
    return M
end
