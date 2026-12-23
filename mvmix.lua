--[[
================================================================
 MV Mix — авто-плейлист музыкальных клипов для VLC 3.x
 Версия 1.0.2
================================================================
 Что делает:
   * запускается ярлыком «MV Mix» (VLC с движком): сканирует локальную
     папку с клипами (пусто = спросить диалогом при первом запуске).
     Обычный VLC плагин не трогает — движок и пункт «Вид → MV Mix» в нём
     не загружаются (они лежат в своём каталоге данных, который VLC
     видит только при запуске ярлыком);
   * строит плейлист в СЛУЧАЙНОМ порядке с правилом:
     один исполнитель — не чаще 1 раза в N файлов подряд
     (N = window, по умолчанию 10);
   * когда проход по папке закончен — сканирует папку заново
     (без удалённых файлов, с новыми) и играет в новом случайном
     порядке (бесконечный режим);
   * выравнивает громкость клипов: при каждой сборке/пересборке плейлиста
     размечает файлы с ПУСТЫМИ метаданными ReplayGain (замер EBU R128
     через ffmpeg.exe, теги дописываются в конец MP4 без перезаписи
     мультимедиа); поправку к каждому клипу применяет сам VLC по тегам.
     Во время воспроизведения ничего не пишется, громкость внутри клипа
     движок не меняет;
   * клип, который на самом деле — транспортный поток MPEG-TS под именем
     .mp4 (метки в него не записать), при подготовке плейлиста
     переконтейнируется в настоящий MP4 без потерь; оригинал переносится
     в папку <папка клипов>_TS_оригиналы;
   * опционально (folder_sync=yes) синхронизирует папку и ВО ВРЕМЯ
     воспроизведения;
   * встроенный Random/Loop VLC выключает — порядок только наш;
   * файл, открытый в окне MV Mix вручную (перетаскиванием, «Медиа →
     Открыть файл»), не прерывает и после него автоплейлист не включается;
     снова запустить — кнопкой «Пересобрать плейлист сейчас» в окне
     настроек или заново ярлыком.

 Исполнитель определяется (в порядке приоритета):
   1) имя подпапки, если файл лежит в "<папка>\<Исполнитель>\...";
   2) часть имени файла до первого " - " (учитываются -, –, —
      и лишние пробелы; регистр не важен: BLIND GUARDIAN =
      Blind Guardian);
   3) если не распознано — файл получает уникальный ключ и
      правилом не ограничивается.

 Настройки: %APPDATA%\vlc\mvmix.cfg (создаётся автоматически
 при первом запуске со значениями по умолчанию) или в окне
 «MV Mix — настройки» (меню VLC: Вид → MV Mix — только в VLC,
 запущенном ярлыком «MV Mix»).

 Настройки сеанса (без названия трека поверх видео, окно одного размера,
 выравнивание громкости по тегам) движок задаёт временными переменными
 VLC — в файл настроек vlcrc ничего не пишется.

 Установка/удаление: см. install.bat / uninstall.bat и README.md.

 Рассчитан на VLC 3.0.24 или новее (в рамках 3.x), Windows 10/11.
================================================================
]]

----------------------------------------------------------------------
-- Константы
----------------------------------------------------------------------
local CONFIG_NAME   = "mvmix.cfg"
-- пустая папка = первый запуск: движок спросит путь диалогом
local DEFAULT_FOLDER = ""

local VIDEO_EXT = {
    mp4 = true, mkv = true, avi = true, flv = true, webm = true,
    mov = true, wmv = true, mpg = true, mpeg = true, m4v = true,
    ts = true, mts = true, m2ts = true, m4v = true, ogv = true,
    ["3gp"] = true, mpg4 = true,
}

----------------------------------------------------------------------
-- Простой экспорт внутренних функций для тестов (test/check_order.lua)
----------------------------------------------------------------------
local M = {}

----------------------------------------------------------------------
-- Логирование. Каждая строка идёт в журнал VLC (Инструменты → Сообщения,
-- виден только пока VLC работает) и в собственный журнал плагина
-- %APPDATA%\vlc\mvmix.log — с датой, остаётся между запусками.
-- Сам файл пишут функции ниже (после файловых утилит и cfg_dir_path),
-- здесь — чистая часть.
----------------------------------------------------------------------
local LOG_NAME = "mvmix.log"
local LOG_MAX  = 300 * 1024      -- байт; стало больше — старая половина строк удаляется
local LOG_BOM  = "\239\187\191"  -- UTF-8 BOM: Блокнот верно показывает кириллицу
local log_info, log_warn, log_err, log_dbg

-- Строка журнала: «дата время [УРОВЕНЬ] сообщение», всегда в одну строку
local function log_line(level, msg, t)
    t = t or os.date("*t") or {}
    local text = (tostring(msg or ""):gsub("%c", " "))
    return string.format("%04d-%02d-%02d %02d:%02d:%02d [%s] %s",
        t.year or 0, t.month or 0, t.day or 0, t.hour or 0, t.min or 0, t.sec or 0,
        level, text)
end
M.log_line = log_line

-- Журнал вырос сверх лимита: оставить вторую половину строк
local function log_trim(old, limit)
    if #old <= limit then return old end
    local lines = {}
    for ln in (old .. "\n"):gmatch("(.-)\r?\n") do lines[#lines + 1] = ln end
    local out = {}
    for i = math.floor(#lines / 2) + 1, #lines do out[#out + 1] = lines[i] end
    local kept = table.concat(out, "\r\n")
    if #kept >= limit then   -- одна строка длиннее лимита: режем по байтам
        kept = (kept:sub(-math.floor(limit / 2)):gsub("^[^\r\n]*", ""))
    end
    return "(старые записи удалены: журнал превысил " .. math.floor(limit / 1024)
        .. " КБ)\r\n" .. kept
end
M.log_trim = log_trim

----------------------------------------------------------------------
-- Строковые утилиты
----------------------------------------------------------------------
local function trim(s)
    return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

-- Ключ для сравнения исполнителей: без регистра, без двойных пробелов
local function norm_key(s)
    s = trim(s):gsub("%s+", " ")
    return s:lower()
end

-- Ключ для сравнения путей Windows (регистр не важен)
local function norml(path)
    path = path:gsub("/", "\\"):gsub("\\+$", "")
    return path:lower()
end

----------------------------------------------------------------------
-- Файлы профиля пользователя — только через vlc.io: он принимает пути
-- в UTF-8 и внутри использует широкие API Windows. Стандартный io идёт
-- через ANSI-кодировку и молча ломается на не-ASCII именах пользователей.
----------------------------------------------------------------------
local function uopen(path, mode)
    mode = mode or "rb"
    if type(vlc.io) == "table" and type(vlc.io.open) == "function" then
        local ok, st = pcall(vlc.io.open, path, mode)
        if ok and st then return st end
        return nil
    end
    -- в сборке VLC без vlc.io — обычный io (пути в ANSI-кодировке: для
    -- не-ASCII путей может не сработать, но это лучше, чем ничего)
    local ok, st = pcall(io.open, path, mode)
    if ok and st then return st end
    return nil
end

local function uread_text(path)
    local st = uopen(path, "rb")
    if not st then return nil end
    local s = st:read("*a") or ""
    st:close()
    return s
end

local function uwrite_text(path, text)
    local st = uopen(path, "wb")
    if not st then return false end
    st:write(text)
    st:flush()
    st:close()
    return true
end

local function uexists(path)
    local st = uopen(path, "rb")
    if not st then return false end
    st:close()
    return true
end

local function uremove(path) pcall(vlc.io.unlink, path) end

local read_file_text = uread_text

----------------------------------------------------------------------
-- Парсер исполнителя из имени файла (без расширения)
----------------------------------------------------------------------
-- Возвращает: artist (строка) | nil. Разделитель: " - " (тире любое:
-- дефис, среднее или длинное), пробелы вокруг могут быть множественные.
local function parse_artist(base)
    -- приводим «тире-похожие» к обычному дефису (простая замена,
    -- многосимвольные UTF-8 последовательности не ломаются)
    local s = base:gsub("–", "-"):gsub("—", "-")
    local artist = s:match("^%s*(.-)%s*%-%s+.+$")
    if artist then
        artist = trim(artist)
        if #artist > 0 then return artist end
    end
    return nil
end
M.parse_artist = parse_artist

----------------------------------------------------------------------
-- Метаданные громкости (ReplayGain) в MP4
----------------------------------------------------------------------
-- VLC 3.0.x читает такие теги только из iTunes-схемы: freeform-атомы «----»
-- (mean = com.apple.iTunes, текст в UTF-8) внутри moov/udta/meta/ilst.
-- Схема mdta/keys, которую пишет ffmpeg, для VLC невидима.
--
-- Запись сделана без перезаписи мультимедиа: новый moov с тегами
-- дописывается в конец файла, а старый moov помечается как «free».
-- Смещения чанков в mdat при этом не меняются, переименование не нужно,
-- и между шагами файл всегда остаётся рабочим.

local RG_PEAK_MARGIN_DB = 1.0   -- запас по истинному пику при разметке

local function be32(n)
    n = math.floor(n) % 4294967296
    return string.char(math.floor(n / 16777216) % 256, math.floor(n / 65536) % 256,
                       math.floor(n / 256) % 256, n % 256)
end

local function rd32(s, i)
    local a, b, c, d = s:byte(i, i + 3)
    if not d then return nil end
    return a * 16777216 + b * 65536 + c * 256 + d
end

-- Дочерние коробки диапазона [s, e] строки buf: { off, size, hdr, type }
-- (off — 1-индексная позиция коробки, hdr — длина заголовка;
--  size == 0 означает «до конца диапазона», size == 1 — 64-битный размер)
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
M.child_boxes = child_boxes

-- Путь до ilst внутри полезной нагрузки moov: первый из «корней», которые
-- перебирает VLC (moov/udta/meta/ilst) — значит, теги там будут увидены
local function find_ilst(moov)
    for _, b in ipairs(child_boxes(moov, 1, #moov)) do
        if b.type == "udta" then
            local us, ue = b.off + b.hdr, b.off + b.size - 1
            for _, m in ipairs(child_boxes(moov, us, ue)) do
                if m.type == "meta" then
                    local ms = m.off + m.hdr + 4      -- meta — fullbox: +4 байта
                    for _, il in ipairs(child_boxes(moov, ms, m.off + m.size - 1)) do
                        if il.type == "ilst" then
                            return { udta = b, meta = m, ilst = il }
                        end
                    end
                end
            end
        end
    end
    return nil
end

-- Теги ReplayGain из полезной нагрузки moov: { gain_db, peak } | nil
local function parse_rg_from_moov(moov)
    local path = find_ilst(moov)
    if not path then return nil end
    local il = path.ilst
    local tags = {}
    for _, b in ipairs(child_boxes(moov, il.off + il.hdr, il.off + il.size - 1)) do
        if b.type == "----" then
            local name, value
            for _, sb in ipairs(child_boxes(moov, b.off + b.hdr, b.off + b.size - 1)) do
                if sb.type == "name" and sb.size > sb.hdr + 4 then
                    name = moov:sub(sb.off + sb.hdr + 4, sb.off + sb.size - 1)
                elseif sb.type == "data" and sb.size > sb.hdr + 8 then
                    value = moov:sub(sb.off + sb.hdr + 8, sb.off + sb.size - 1) -- тип(4) + локаль(4)
                end
            end
            if name and value and value ~= "" then tags[name:upper()] = value end
        end
    end
    local function num(v)
        if not v then return nil end
        return tonumber((v:match("^%s*([%+%-]?%d+%.?%d*)")))
    end
    local gain = num(tags.REPLAYGAIN_TRACK_GAIN or tags.REPLAYGAIN_ALBUM_GAIN)
    if not gain then return nil end
    return { gain_db = gain, peak = num(tags.REPLAYGAIN_TRACK_PEAK or tags.REPLAYGAIN_ALBUM_PEAK) }
end
M.parse_rg_from_moov = parse_rg_from_moov

-- Полезная нагрузка moov и смещение самой коробки в файле | nil
local function read_moov(path)
    local st = uopen(path, "rb")
    if not st then return nil end
    local payload, off
    local pos = 0
    for _ = 1, 128 do                      -- не более 128 верхнеуровневых коробок
        local h = st:read(8)
        if not h or #h < 8 then break end
        local size, hdr, typ = rd32(h, 1), 8, h:sub(5, 8)
        if size == 1 then
            local big = st:read(8)
            if not big or #big < 8 or rd32(big, 1) ~= 0 then break end
            size, hdr = rd32(big, 5), 16
        end
        if typ == "moov" then
            off = pos
            if size == 0 then
                payload = st:read("*a") or ""
            elseif size >= hdr then
                local want = size - hdr
                payload = st:read(want) or ""
                if #payload ~= want then payload = nil end
            end
            break
        end
        if size == 0 or size < hdr then break end
        if st:seek("set", pos + size) ~= pos + size then break end
        pos = pos + size
    end
    st:close()
    if payload and payload ~= "" then return payload, off end
    return nil
end

-- Теги ReplayGain файла: { gain_db, peak } | nil (нет тегов / не MP4)
local function read_rg_tags(path)
    local ok, moov = pcall(read_moov, path)
    if not ok or not moov then return nil end
    local okp, tags = pcall(parse_rg_from_moov, moov)
    if okp and tags then return tags end
    return nil
end
M.read_rg_tags = read_rg_tags

-- Атом «----» (iTunes freeform): mean = com.apple.iTunes, name, data (UTF-8)
local function box(typ, body)
    return be32(8 + #body) .. typ .. body
end

local function rg_atom(name, text)
    return box("----", box("mean", "\0\0\0\0" .. "com.apple.iTunes")
                    .. box("name", "\0\0\0\0" .. name)
                    .. box("data", "\0\0\0\1\0\0\0\0" .. text))
end

local function rg_is_name(s)
    return s:upper():sub(1, 11) == "REPLAYGAIN_"
end

-- Новая полезная нагрузка moov с тегами ReplayGain (старые RG-атомы
-- заменяются). Если udta/meta/ilst ещё нет — создаётся в конце moov.
local function build_moov_with_tags(moov, atoms)
    local path = find_ilst(moov)
    if not path then
        local ilst = box("ilst", table.concat(atoms))
        -- hdlr: version/flags(4), pre_defined(4), тип «mdir», reserved(12), имя("")
        local hdlr = box("hdlr", "\0\0\0\0\0\0\0\0mdir" .. ("\0"):rep(13))
        local meta = box("meta", "\0\0\0\0" .. hdlr .. ilst)
        return moov .. box("udta", meta)
    end
    local il = path.ilst
    local s, e = il.off + il.hdr, il.off + il.size - 1
    local keep = {}
    for _, b in ipairs(child_boxes(moov, s, e)) do
        local drop = false
        if b.type == "----" then
            for _, sb in ipairs(child_boxes(moov, b.off + b.hdr, b.off + b.size - 1)) do
                if sb.type == "name" and sb.size > sb.hdr + 4
                   and rg_is_name(moov:sub(sb.off + sb.hdr + 4, sb.off + sb.size - 1)) then
                    drop = true
                end
            end
        end
        if not drop then keep[#keep + 1] = moov:sub(b.off, b.off + b.size - 1) end
    end
    local inner = table.concat(keep) .. table.concat(atoms)
    local delta = #inner - (e - s + 1)
    local payload = moov:sub(1, s - 1) .. inner .. moov:sub(e + 1)
    -- выросли ilst, meta и udta
    for _, bx in ipairs({ il, path.meta, path.udta }) do
        local old = rd32(payload, bx.off)
        if old + delta > 4294967295 then
            -- 64-битный размер: заголовок расширяется, не поддерживаем
            return nil, "ilst слишком велик"
        end
        payload = payload:sub(1, bx.off - 1) .. be32(old + delta) .. payload:sub(bx.off + 4)
    end
    return payload
end
M.build_moov_with_tags = build_moov_with_tags

-- Число в теге всегда с точкой (string.format зависит от локали)
local function fmt_num(fmt, x)
    local s = string.format(fmt, x):gsub(",", ".")
    return s
end
M.fmt_num = fmt_num

-- Записывает теги ReplayGain в MP4. Возвращает true | nil, сообщение об ошибке.
local function write_rg_tags(path, gain_db, peak_lin)
    local moov, off = read_moov(path)
    if not moov then return nil, "не удалось прочитать moov (это MP4/MOV?)" end
    local g = fmt_num("%+.2f", gain_db) .. " dB"
    local p = fmt_num("%.6f", peak_lin)
    local atoms = {}
    for _, n in ipairs({ "REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_ALBUM_GAIN",
                         "replaygain_track_gain", "replaygain_album_gain" }) do
        atoms[#atoms + 1] = rg_atom(n, g)
    end
    for _, n in ipairs({ "REPLAYGAIN_TRACK_PEAK", "REPLAYGAIN_ALBUM_PEAK",
                         "replaygain_track_peak", "replaygain_album_peak" }) do
        atoms[#atoms + 1] = rg_atom(n, p)
    end
    local newpayload, berr = build_moov_with_tags(moov, atoms)
    if not newpayload then return nil, berr end
    local newmoov = be32(8 + #newpayload) .. "moov" .. newpayload
    local check = parse_rg_from_moov(newpayload)
    if not (check and math.abs(check.gain_db - gain_db) < 0.006) then
        return nil, "сбой сборки moov — файл не изменён"
    end

    local st = uopen(path, "r+b")
    if not st then return nil, "не удалось открыть файл на запись (файл сейчас проигрывается?)" end
    local orig_size = st:seek("end", 0)
    local ok, err = pcall(function()
        st:write(newmoov)
        st:flush()
        st:seek("set", off + 4)
        st:write("free")
        st:flush()
    end)
    if not ok then
        -- откат: всё, что успело дописаться, превращаем в безвредный «free»
        pcall(function()
            local endpos = st:seek("end", 0)
            if endpos - orig_size >= 8 then
                st:seek("set", orig_size)
                st:write(be32(endpos - orig_size) .. "free")
                st:flush()
            end
        end)
    end
    pcall(function() st:close() end)
    if not ok then return nil, "ошибка записи: " .. tostring(err) end
    return true
end
M.write_rg_tags = write_rg_tags

-- Значения тегов для файла с измеренными громкостью (LUFS) и истинным пиком
-- (dBTP): нужная поправка (дБ), «пик с запасом» (линейно) и поправка,
-- которую реально позволит «Защита пиков» VLC (не сильнее 1/peak).
local function rg_values_for(lufs_i, tp_db, target)
    local gain = target - lufs_i
    local peak = 10 ^ ((tp_db + RG_PEAK_MARGIN_DB) / 20)
    -- math.log10, а не math.log(x, 10): в Lua внутри VLC (5.1) второй
    -- аргумент игнорируется и возвращается натуральный логарифм
    return gain, peak, math.min(gain, -20 * math.log10(peak))
end
M.rg_values_for = rg_values_for

----------------------------------------------------------------------
-- Сканирование папки
----------------------------------------------------------------------
local function list_dir(path)
    local ok, t = pcall(vlc.io.readdir, path)
    if ok and type(t) == "table" then
        local names = {}
        for _, n in pairs(t) do
            if n ~= "." and n ~= ".." then names[#names + 1] = n end
        end
        return names
    end
    return nil
end

local function is_dir(path)
    local ok, t = pcall(vlc.io.readdir, path)
    return ok and type(t) == "table"
end

-- Сканирует folder. Возвращает массив записей:
-- { path, lpath, display, artist_key, artist_display, unparsed, uri }
-- или nil, если папка недоступна.
local function scan_folder(folder, recursive)
    folder = folder:gsub("[\\/]+$", "")
    -- адрес файла (vlc.strings.make_uri) VLC строит только по пути вида
    -- Windows: есть в пути прямая черта и кириллица — адрес не создаётся, и
    -- плейлист выходит пустым. Папку, вписанную с «/» (как её могли набрать
    -- от руки в настройках), приводим к виду «D:\папка»
    folder = folder:gsub("/", "\\")
    local files = {}
    local stack = { { path = folder, depth = 0, artist = nil } }
    while #stack > 0 do
        local d = table.remove(stack)
        local names = list_dir(d.path)
        if names then
            for _, n in ipairs(names) do
                local full = d.path .. "\\" .. n
                local ext = n:match("%.([^%.]+)$")
                ext = ext and ext:lower() or nil
                if ext and VIDEO_EXT[ext] then
                    local base = n:match("^(.*)%.[^%.]+$") or n
                    local artist, key
                    if d.artist then                 -- файл в подпапке
                        artist = trim(d.artist)
                        key = norm_key(artist)
                    else                             -- разбираем имя файла
                        artist = parse_artist(base)
                        key = artist and norm_key(artist) or nil
                    end
                    local ok_uri, uri = pcall(vlc.strings.make_uri, full)
                    files[#files + 1] = {
                        path           = full,
                        lpath          = norml(full),
                        display        = base,
                        artist_display = artist,
                        artist_key     = key or ("@" .. norml(full)),
                        unparsed       = (key == nil and d.artist == nil),
                        uri            = (ok_uri and uri) or nil,
                    }
                elseif recursive and is_dir(full) then
                    stack[#stack + 1] = {
                        path   = full,
                        depth  = d.depth + 1,
                        artist = d.artist or n, -- подпапка верхнего уровня = исполнитель
                    }
                end
            end
        end
    end
    if #files == 0 then
        -- папка существует, но видео нет — это не ошибка
        local _, t = pcall(vlc.io.readdir, folder)
        if type(t) == "table" then return files end
        return nil
    end
    return files
end
M.scan_folder = scan_folder

----------------------------------------------------------------------
-- Перемешивание с правилом «не чаще 1 раза в window файлов»
----------------------------------------------------------------------
-- items : массив записей (нужен artist_key)
-- window: минимальная дистанция между треками одного исполнителя
-- recent: массив artist_key недавно игравших (свежие — в конце);
--         виртуально ставится перед началом нового порядка,
--         чтобы правило соблюдалось и на стыке.
-- Возвращает: order (массив записей), stats {forced, artists, window_eff}
-- Если правило невыполнимо (у исполнителя больше треков, чем позволяет
-- окно), эффективное окно автоматически сужается до максимально
-- возможного разведения: W_eff = floor((N-1)/(max_count-1)).
-- forced — число фактических нарушений ЗАПРОШЕННОГО окна.
local function count_violations(order, window, recent)
    local last = {}
    local t0 = -#recent
    for i, k in ipairs(recent) do last[k] = t0 + i - 1 end
    local v = 0
    for t, it in ipairs(order) do
        local lp = last[it.artist_key]
        if lp and (t - 1) - lp < window then v = v + 1 end
        last[it.artist_key] = t - 1
    end
    return v
end

local function spaced_shuffle(items, window, recent)
    window = math.max(2, math.floor(tonumber(window) or 10))
    recent = recent or {}

    -- очередь треков каждого исполнителя (случайный порядок внутри)
    local queue, remaining, artist_list = {}, {}, {}
    local N = #items
    local maxc = 0
    for _, it in ipairs(items) do
        local k = it.artist_key
        if not queue[k] then
            queue[k] = {}
            remaining[k] = 0
            artist_list[#artist_list + 1] = k
        end
        queue[k][#queue[k] + 1] = it
        remaining[k] = remaining[k] + 1
        if remaining[k] > maxc then maxc = remaining[k] end
    end
    for _, q in pairs(queue) do
        for i = #q, 2, -1 do -- Фишер–Йетс
            local j = math.random(i)
            q[i], q[j] = q[j], q[i]
        end
    end

    -- эффективное окно: если какой-то исполнитель занимает слишком
    -- большую долю, разводим на максимально возможную дистанцию
    local w_eff = window
    if maxc > 1 and maxc < N then
        local wmax = math.floor((N - 1) / (maxc - 1))
        if wmax < w_eff then w_eff = math.max(1, wmax) end
    end

    -- виртуальные позиции недавних исполнителей: -#recent .. -1
    local last_pos = {}
    local t0 = -#recent
    for i, k in ipairs(recent) do
        last_pos[k] = t0 + (i - 1)
    end

    local order = {}
    for t = 0, N - 1 do
        -- выбираем среди доступных исполнителя с максимальным остатком
        local best, cands = -1, {}
        for _, k in ipairs(artist_list) do
            if remaining[k] > 0 then
                local lp = last_pos[k]
                if lp == nil or (t - lp) >= w_eff then
                    if remaining[k] > best then
                        best = remaining[k]
                        cands = { k }
                    elseif remaining[k] == best then
                        cands[#cands + 1] = k
                    end
                end
            end
        end
        local pick
        if #cands > 0 then
            pick = cands[math.random(#cands)]
        else
            -- все заблокированы (экзотика после сужения окна):
            -- берём самого "давнего"
            local oldest = math.huge
            for _, k in ipairs(artist_list) do
                if remaining[k] > 0 then
                    local lp = last_pos[k]
                    if lp == nil then lp = -math.huge end
                    if lp < oldest then oldest = lp; pick = k end
                end
            end
        end
        local q = queue[pick]
        order[#order + 1] = table.remove(q, 1)
        remaining[pick] = remaining[pick] - 1
        last_pos[pick] = t
    end
    return order, {
        forced     = count_violations(order, window, recent),
        artists    = #artist_list,
        window_eff = w_eff,
    }
end
M.spaced_shuffle = spaced_shuffle

----------------------------------------------------------------------
-- Конфигурация (%APPDATA%\vlc\mvmix.cfg)
----------------------------------------------------------------------
local cfg = {
    folder            = DEFAULT_FOLDER,
    window            = 10,
    poll              = 5,      -- секунд между проверками статуса (конец прохода)
    recursive         = false,  -- сканировать подпапки
    folder_sync       = false,  -- синхронизировать папку ВО ВРЕМЯ воспроизведения
    hide_track_title  = true,   -- не показывать название трека поверх видео
    fixed_video_window = true,  -- не менять размер окна между клипами
    restart_on_stop   = true,   -- пересобирать и играть при остановке/конец прохода
    -- громкость
    target_lufs       = -16,    -- целевая громкость при разметке, LUFS
}

local function bool_val(v, def)
    v = v:lower()
    if v == "yes" or v == "true" or v == "1" or v == "on" then return true end
    if v == "no" or v == "false" or v == "0" or v == "off" then return false end
    return def
end

-- Прерываемый сон порциями: при закрытии VLC mwait выбросит
-- "Interrupted." и циклы завершатся корректно
local function sleep_us(us)
    local deadline = vlc.misc.mdate() + us
    while vlc.misc.mdate() < deadline do
        vlc.misc.mwait(math.min(deadline, vlc.misc.mdate() + 250000))
    end
end

local function default_cfg_text()
    return table.concat({
        "# MV Mix — настройки (кодировка UTF-8)",
        "# Править можно и здесь, и в окне: Вид → MV Mix (окно есть только в VLC,",
        "# запущенном ярлыком «MV Mix»; в обычном VLC пункта в меню нет).",
        "# Автоплейлист запускается ярлыком «MV Mix»; обычный VLC плагин",
        "# не трогает. Сторонний файл, открытый в окне MV Mix, играет до конца,",
        "# автоплейлист после него не включается: снова запустить — кнопкой",
        "# «Пересобрать плейлист сейчас» в окне настроек или заново ярлыком.",
        "# Папка с музыкальными видео (пусто = спросить при запуске):",
        "folder=",
        "# Минимальная дистанция между клипами одного исполнителя (файлов):",
        "window=10",
        "# Интервал проверки статуса воспроизведения (реакция на конец прохода), секунд:",
        "poll=5",
        "# Сканировать подпапки (в подпапке верхнего уровня ищется исполнитель):",
        "recursive=no",
        "# Синхронизировать папку ВО ВРЕМЯ воспроизведения (удаление старых/добавление",
        "# новых файлов в непроигранной части). По умолчанию папка сканируется только",
        "# при запуске и при пересборке в конце прохода:",
        "folder_sync=no",
        "# Не показывать название трека поверх видео:",
        "hide_track_title=yes",
        "# Не менять размер видеоокна между клипами разного разрешения",
        "# (переключение спокойнее: без скачков окна, картинка вписывается):",
        "fixed_video_window=yes",
        "# Пересобирать плейлист и продолжать при остановке/конце прохода:",
        "restart_on_stop=yes",
        "",
        "# --- Громкость ---",
        "# Целевая громкость при разметке метаданных, LUFS",
        "# (−16 — как у большинства стриминговых сервисов; клипы тише поднимаются,",
        "# громче — опускаются, перегрузка пиков не допускается):",
        "target_lufs=-16",
        "",
    }, "\r\n")
end
M.default_cfg_text = default_cfg_text

local function cfg_dir_path()
    local ok, dir = pcall(vlc.config.configdir)
    return (ok and type(dir) == "string" and dir ~= "" and dir) or "."
end
M.cfg_dir_path = cfg_dir_path

----------------------------------------------------------------------
-- Журнал плагина — файл в каталоге профиля. vlc.io.open не добавляет строки
-- (режим "a" перезаписывает файл), поэтому файл читается и пишется целиком.
-- Отказ журнала не должен мешать движку — под pcall. Отладочные строки
-- идут только в журнал VLC.
----------------------------------------------------------------------
local function log_to_file(level, msg)
    local path = cfg_dir_path() .. "\\" .. LOG_NAME
    local old = log_trim(uread_text(path) or "", LOG_MAX)
    if old:sub(1, 3) ~= LOG_BOM then old = LOG_BOM .. old end
    uwrite_text(path, old .. log_line(level, msg) .. "\r\n")
end
M.log_to_file = log_to_file

log_info = function(msg) pcall(log_to_file, "INFO",  msg) pcall(vlc.msg.info, "[mvmix] " .. msg) end
log_warn = function(msg) pcall(log_to_file, "WARN",  msg) pcall(vlc.msg.warn, "[mvmix] " .. msg) end
log_err  = function(msg) pcall(log_to_file, "ERROR", msg) pcall(vlc.msg.err,  "[mvmix] " .. msg) end
log_dbg  = function(msg) pcall(vlc.msg.dbg, "[mvmix] " .. msg) end

-- Отделённый запуск PowerShell-скрипта через wscript: os.execute не ждёт
-- его завершения (прямой запуск powershell подвешивал intf-поток).
-- Все пути собираются ВНУТРИ VBScript из переменной окружения APPDATA —
-- в кодировке Unicode, поэтому работает при любых именах пользователей;
-- через командную строку ничего не-ASCII не передаётся.
--   ps1_rel — путь к скрипту относительно %APPDATA% (с обратными слэшами);
--   vbs_rel — имя .vbs-файла относительно %APPDATA%\vlc;
--   arg     — значение переменной окружения MVMIX_ARG для скрипта (| nil).
-- ВАЖНО про Lua-строки: «\» в них удваивается ("\v" — это вертикальная
-- табуляция, а не обратный слэш с буквой). Кавычки в VBS не удваиваем —
-- берём через Chr(34), чтобы не зависеть от подсчёта кавычек.
local function vbs_body(ps1_rel, arg)
    local lines = {
        'Dim sh, p, c',
        'Set sh = CreateObject("WScript.Shell")',
        'p = sh.Environment("PROCESS")("APPDATA") & "' .. ps1_rel .. '"',
    }
    if arg and arg ~= "" then
        lines[#lines + 1] = 'sh.Environment("PROCESS")("MVMIX_ARG") = "' .. arg .. '"'
    end
    lines[#lines + 1] = 'c = "powershell -NoProfile -ExecutionPolicy Bypass '
        .. '-WindowStyle Hidden -File " & Chr(34) & p & Chr(34)'
    lines[#lines + 1] = 'sh.Run c, 0, False'
    return table.concat(lines, "\r\n") .. "\r\n"
end
M.vbs_body = vbs_body

local function run_detached(vbs_rel, ps1_rel, arg)
    local body = vbs_body(ps1_rel, arg)
    local f = uopen(cfg_dir_path() .. "\\" .. vbs_rel, "wb")
    if not f then return false end
    f:write("\255\254", (body:gsub(".", "%1\0")))   -- UTF-16LE с BOM
    f:flush()
    f:close()
    os.execute('wscript.exe "%APPDATA%\\vlc\\' .. vbs_rel .. '"')
    return true
end
M.run_detached = run_detached

local function load_config()
    local path = cfg_dir_path() .. "\\" .. CONFIG_NAME

    local content = uread_text(path)
    if content == nil then
        if uwrite_text(path, default_cfg_text()) then
            log_info("создан конфиг по умолчанию: " .. path)
        else
            log_warn("не удалось создать конфиг " .. path .. " — работаю на значениях по умолчанию")
        end
        return nil
    end
    content = content:gsub("^\239\187\191", "") -- UTF-8 BOM

    for line in content:gmatch("[^\r\n]+") do
        line = trim((line:gsub("#.*$", "")))
        -- [%w_]: в Lua %w не включает "_", а у нас есть folder_sync и
        -- restart_on_stop — без подчёркивания ключи молча игнорировались
        local k, v = line:match("^([%w_]+)%s*=%s*(.-)%s*$")
        if k and v ~= nil then
            if v == "" then
                -- пустое значение осмысленно только для folder:
                -- пустой путь = первый запуск, спросить диалогом
                if k == "folder" then cfg.folder = "" end
            elseif k == "folder" then cfg.folder = v
            elseif k == "window" then cfg.window = math.floor(tonumber(v) or cfg.window)
            elseif k == "poll" then cfg.poll = math.floor(tonumber(v) or cfg.poll)
            elseif k == "recursive" then cfg.recursive = bool_val(v, cfg.recursive)
            elseif k == "folder_sync" then cfg.folder_sync = bool_val(v, cfg.folder_sync)
            elseif k == "hide_track_title" then cfg.hide_track_title = bool_val(v, cfg.hide_track_title)
            elseif k == "fixed_video_window" then cfg.fixed_video_window = bool_val(v, cfg.fixed_video_window)
            elseif k == "restart_on_stop" then cfg.restart_on_stop = bool_val(v, cfg.restart_on_stop)
            elseif k == "target_lufs" then cfg.target_lufs = tonumber(v) or cfg.target_lufs
            end
        end
    end
    cfg.window = math.max(2, cfg.window)
    cfg.poll = math.max(2, cfg.poll)
    cfg.target_lufs = math.max(-30, math.min(-8, cfg.target_lufs))
    log_info(string.format("конфиг: папка=%s, окно=%d, опрос=%d c, рекурсия=%s, folder_sync=%s, "
        .. "цель громкости=%s LUFS",
        cfg.folder, cfg.window, cfg.poll, tostring(cfg.recursive), tostring(cfg.folder_sync),
        tostring(cfg.target_lufs)))
    return content
end

----------------------------------------------------------------------
-- Состояние
----------------------------------------------------------------------
local state = {
    owned             = false,   -- мы управляли плейлистом
    grace_until       = 0,       -- до этого времени стоп не трактуем как конец
    last_order        = nil,     -- последний полный порядок (для стыка проходов)
    end_rebuilt       = false,   -- защита от повторной пересборки конца
    cfg_raw           = nil,     -- сырое содержимое mvmix.cfg (детект изменений)
    our_ids           = {},      -- элементы плейлиста, поставленные движком: пока играет
                                 -- один из них, движок управляет воспроизведением
    -- разметка метаданных громкости (при сборке плейлиста)
    tag_failed        = {},      -- файлы, у которых замер не удался (до конца сеанса)
    worker_restarts   = 0,       -- перезапусков рабочего процесса в текущей разметке
}

----------------------------------------------------------------------
-- Экранные опции и звук: переключение клипов поспокойнее.
-- VLC 3.x не умеет gapless — короткая чёрная пауза между клипами
-- остаётся, но убираем два самых заметных эффекта: надпись названия
-- трека поверх видео и скачки размера окна при разном разрешении.
----------------------------------------------------------------------
-- Настройка на сеанс MV Mix — только временными переменными VLC, без записи
-- в конфигурацию (vlc.config.set): записанное так попадает в vlcrc, если во
-- время сеанса нажать «Сохранить» в настройках VLC, — и обычный VLC остался
-- бы с нашими значениями. Переменные живут, пока открыт этот VLC.
-- Переменная libvlc достаётся всему, что читает настройку позже (видеоокно,
-- новый звуковой выход); звуковой выход, созданный раньше движка, держит
-- собственную копию режима ReplayGain — правим и её.
-- Целочисленную переменную из Lua создать нельзя: выйдет вещественная, а
-- VLC ждёт целый тип. Единственную такую опцию (qt-continue) передаёт VLC
-- запускающий сценарий ярлыка (--qt-continue=0)
local function var_set(obj, name, value, create_missing)
    local _, cur = pcall(vlc.var.get, obj, name)
    if cur == nil then
        if create_missing then pcall(vlc.var.create, obj, name, value) end
    else
        pcall(vlc.var.set, obj, name, value)
    end
end

local function session_option(name, value)
    local ok, lib = pcall(vlc.object.libvlc)
    if ok and lib then var_set(lib, name, value, name ~= "qt-continue") end
    local ok_aout, aout = pcall(vlc.object.aout)
    if ok_aout and aout then var_set(aout, name, value, false) end
end

local function apply_screen_options()
    -- внимание к типам: переменная создаётся того же типа, что значение
    -- Lua (true/false, строка, число) — булевы опции только true/false
    -- qt-continue: 0=Never, 1=Ask, 2=Always (!). Нам нужен 0 — никогда
    -- не возобновлять позицию: каждый проход всегда с начала клипа.
    -- Переменную (целого типа) создаёт сценарий ярлыка --qt-continue=0
    session_option("qt-continue", 0)
    if cfg.hide_track_title then
        -- video-title-show читается при создании видеоокна, поэтому
        -- применяется с первого же клипа; при выключенной надписи
        -- video-title-timeout VLC не смотрит
        session_option("video-title-show", false)
    end
    if cfg.fixed_video_window then
        -- окно не подстраивается под разрешение клипа: картинка
        -- вписывается, окно не "прыгает" между клипами
        session_option("qt-video-autoresize", false)
    end
    -- ReplayGain: теги применяются только в режиме track/album (по умолчанию
    -- у VLC — «нет»). Установщик в vlcrc ничего не пишет — обычный VLC
    -- плагин не трогает, — поэтому режим задаётся здесь, на сеанс MV Mix.
    -- Режим читается с копии звукового выхода, преамп и защита пиков —
    -- на лету из libvlc/конфигурации: session_option закрывает оба случая
    session_option("audio-replay-gain-mode", "album")
    session_option("audio-replay-gain-default", -5)
    session_option("audio-replay-gain-preamp", 0.0)
    session_option("audio-replay-gain-peak-protection", true)
    -- «Усиление звука» движок не меняет: на всякий случай 1.0
    session_option("gain", 1.0)
end

----------------------------------------------------------------------
-- Помощники плейлиста
----------------------------------------------------------------------
local function pl_items()
    local ok, pl = pcall(vlc.playlist.get, "playlist", false)
    if ok and pl and pl.children then return pl.children end
    return {}
end

local function pl_current_id()
    local ok, id = pcall(vlc.playlist.current)
    if ok and type(id) == "number" and id >= 0 then return id end
    return nil
end

local function decode_path(uri)
    local ok, p = pcall(vlc.strings.make_path, uri)
    if ok and type(p) == "string" then return p end
    return nil
end

local function modes_off()
    pcall(vlc.playlist.random, "off")   -- иначе VLC перемешает наш порядок
    pcall(vlc.playlist.loop, "off")     -- пересборкой управляем сами
    pcall(vlc.playlist.repeat_, "off")
end

----------------------------------------------------------------------
-- Полная пересборка: скан папки -> разметка файлов с пустыми тегами ->
-- порядок -> плейлист -> играем
----------------------------------------------------------------------
-- определяются ниже (разметка метаданных громкости)
local untagged_files, tag_files, foreign_item_present

local function full_rebuild(reason)
    if trim(cfg.folder or "") == "" then
        log_warn("папка не задана — плейлист не собирается")
        state.grace_until = vlc.misc.mdate() + cfg.poll * 1000000
        return false
    end
    local files = scan_folder(cfg.folder, cfg.recursive)
    if not files then
        log_err("папка недоступна: " .. cfg.folder .. " — повторю попытку позже")
        state.grace_until = vlc.misc.mdate() + cfg.poll * 1000000
        return false
    end
    if #files == 0 then
        log_warn("в папке нет видеофайлов: " .. cfg.folder)
        state.grace_until = vlc.misc.mdate() + cfg.poll * 1000000
        return false
    end

    -- Разметка файлов с пустыми метаданными громкости — только здесь, при
    -- сборке плейлиста. Пока она идёт, сборка ждёт; если пользователь тем
    -- временем открыл в VLC свой файл — не мешаем; автоплейлист после
    -- этого файла сам не включается (запуск — из окна настроек или ярлыком).
    local todo, tagged_n, taggable_n = untagged_files(files)
    if #todo > 0 then
        local ok, failed, cancelled = tag_files(todo, reason)
        if cancelled and foreign_item_present() then
            log_info("подготовка плейлиста прекращена: в VLC открыт другой файл — "
                .. "автоплейлист после него не включается")
            state.grace_until = vlc.misc.mdate() + cfg.poll * 1000000
            return false
        end
        tagged_n = tagged_n + ok
    end

    --_recent: исполнители с конца ПРОШЛОГО порядка (правило на стыке проходов)
    local recent = {}
    if state.last_order then
        for i = math.max(1, #state.last_order - cfg.window + 1), #state.last_order do
            recent[#recent + 1] = state.last_order[i].artist_key
        end
    else
        -- Первая сборка за запуск. Жадный алгоритм на первое место всегда
        -- ставит исполнителя с максимумом клипов — и каждый сеанс начинался
        -- бы с одного и того же артиста. Виртуально считаем, что топовые
        -- исполнители «недавно играли» (в случайном порядке) — начало
        -- становится случайным, а правило дистанции не страдает.
        -- Только при запасе: max_count*window <= N (иначе строгий порядок)
        local counts, maxc = {}, 0
        for _, rec in ipairs(files) do
            local k = rec.artist_key
            counts[k] = (counts[k] or 0) + 1
            if counts[k] > maxc then maxc = counts[k] end
        end
        if maxc * cfg.window <= #files then
            local top = {}
            for k, c in pairs(counts) do top[#top + 1] = { k = k, c = c } end
            table.sort(top, function(a, b) return a.c > b.c end)
            local n_top = math.min(cfg.window - 1, #top)
            for i = 1, n_top do recent[i] = top[i].k end
            for i = n_top, 2, -1 do -- случайный порядок виртуальной истории
                local j = math.random(i)
                recent[i], recent[j] = recent[j], recent[i]
            end
        end
    end

    local order, stats = spaced_shuffle(files, cfg.window, recent)
    state.last_order = order

    pcall(vlc.playlist.clear) -- стоп + очистка
    local batch = {}
    for i, rec in ipairs(order) do
        batch[i] = { path = rec.uri, name = rec.display }
    end
    pcall(vlc.playlist.enqueue, batch)
    modes_off()
    local ch = pl_items()
    state.our_ids = {}                      -- список только что собран нами целиком
    for _, it in ipairs(ch) do state.our_ids[it.id] = true end
    if ch[1] then
        pcall(vlc.playlist.gotoitem, ch[1].id) -- детерминированный старт с 1-го
    end

    state.owned = true
    state.grace_until = vlc.misc.mdate() + 5000000 -- 5 c на запуск воспроизведения
    state.end_rebuilt = false

    local unparsed = 0
    for _, rec in ipairs(order) do
        if rec.unparsed then unparsed = unparsed + 1 end
    end
    log_info(string.format(
        "%s: %d файлов, %d исполнителей, не распознано %d, нарушений окна %d%s",
        reason, #order, stats.artists, unparsed, stats.forced,
        stats.forced > 0 and " (исполнитель занимает больше 1/" .. cfg.window .. " папки — разведено максимально)" or ""))
    if taggable_n > 0 then
        log_info(string.format("метаданные громкости: размечено %d из %d файлов MP4/M4V/MOV",
            tagged_n, taggable_n))
    end
    return true
end

----------------------------------------------------------------------
-- Горячая перезагрузка настроек: окно MV Mix (расширение в меню
-- «Вид → MV Mix») пишет mvmix.cfg и может поставить маркер
-- mvmix.reload для немедленной пересборки плейлиста
----------------------------------------------------------------------
local function check_config_changes()
    local marker = cfg_dir_path() .. "\\mvmix.reload"
    if uexists(marker) then
        uremove(marker)
        full_rebuild("пересборка по команде из окна настроек")
        return
    end
    local raw = read_file_text(cfg_dir_path() .. "\\" .. CONFIG_NAME)
    if raw ~= nil and raw ~= state.cfg_raw then
        local prev = { folder = cfg.folder, window = cfg.window, recursive = cfg.recursive }
        state.cfg_raw = load_config()
        apply_screen_options()
        if cfg.folder ~= prev.folder or cfg.window ~= prev.window or cfg.recursive ~= prev.recursive then
            full_rebuild("настройки изменены")
        else
            log_info("настройки обновлены без пересборки плейлиста")
        end
    end
end

----------------------------------------------------------------------
-- Первая настройка: путь к папке задаётся диалогом при запуске.
-- Движок (intf) не имеет своих диалогов, поэтому показываем
-- родной Windows InputBox через PowerShell: скрипт запускается
-- ОТДЕЛЁННО (start /min), а ответ ждём прерываемым опросом файла —
-- закрытие VLC не блокируется открытым диалогом.
----------------------------------------------------------------------
local PS1_NAME  = "mvmix_first.ps1"
local ANS_NAME  = "mvmix_first.answer"

local function folder_accessible(p)
    local ok, t = pcall(vlc.io.readdir, p) -- только vlc.io: UTF-8 пути
    return ok and type(t) == "table"
end

-- Закрыть висящие диалоги прошлого вопроса (если переспрашиваем)
local function kill_stale_dialogs(dir)
    local kps = dir .. "\\mvmix_first_kill.ps1"
    local script = "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" "
        .. "| Where-Object { $_.CommandLine -like '*mvmix_first.ps1*' } "
        .. "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force }\n"
    if not uwrite_text(kps, script) then return end
    run_detached("mvmix_first_kill.vbs", "\\vlc\\mvmix_first_kill.ps1", nil)
    vlc.misc.mwait(vlc.misc.mdate() + 500000)   -- дать скрипту время сработать
end

-- Показывает диалог; возвращает введённую строку ("" = отмена/таймаут)
local function ask_folder_dialog(errmsg)
    local dir  = cfg_dir_path()
    local ps1  = dir .. "\\" .. PS1_NAME
    local ans  = dir .. "\\" .. ANS_NAME
    kill_stale_dialogs(dir)
    uremove(ans)

    local prompt = "Укажите путь к папке с музыкальными видео (например, D:\\Clips)"
    if errmsg and errmsg ~= "" then prompt = errmsg .. "  " .. prompt end
    local esc = prompt:gsub("'", "''")
    -- WinForms-диалог с TopMost: гарантированно виден поверх окна VLC
    -- (InputBox из скрытой консоли оказывался невидимым)
    local script = table.concat({
        "Add-Type -AssemblyName System.Windows.Forms",
        "[string]$p = '" .. esc .. "'",
        "[string]$ans = '" .. ans:gsub("'", "''") .. "'",
        "$f = New-Object System.Windows.Forms.Form",
        "$f.Text = 'MV Mix - first setup'",
        "$f.TopMost = $true",
        "$f.StartPosition = 'CenterScreen'",
        "$f.FormBorderStyle = 'FixedDialog'",
        "$f.MaximizeBox = $false; $f.MinimizeBox = $false",
        "$f.Width = 540; $f.Height = 200",
        "$l = New-Object System.Windows.Forms.Label",
        "$l.Text = $p; $l.SetBounds(12, 12, 500, 46)",
        "$t = New-Object System.Windows.Forms.TextBox",
        "$t.SetBounds(12, 64, 500, 26)",
        "$bok = New-Object System.Windows.Forms.Button",
        "$bok.Text = 'OK'; $bok.SetBounds(340, 106, 84, 32); $bok.DialogResult = 'OK'",
        "$bca = New-Object System.Windows.Forms.Button",
        "$bca.Text = 'Cancel'; $bca.SetBounds(430, 106, 84, 32); $bca.DialogResult = 'Cancel'",
        "[void]$f.Controls.AddRange(@($l, $t, $bok, $bca))",
        "$f.AcceptButton = $bok; $f.CancelButton = $bca",
        "[void]$f.ShowDialog()",
        "[IO.File]::WriteAllText($ans, $t.Text, (New-Object System.Text.UTF8Encoding($false)))",
    }, "\n")
    -- UTF-8 BOM — чтобы PowerShell понял кириллицу в тексте приглашения
    if not uwrite_text(ps1, "\239\187\191" .. script) then return "" end

    -- Запуск ОТДЕЛЁННЫЙ (wscript): os.execute не ждёт закрытия диалога —
    -- прямой запуск powershell подвешивал intf-поток и мешал закрыть VLC
    if not run_detached("mvmix_first.vbs", "\\vlc\\mvmix_first.ps1", nil) then return "" end

    -- ждём ответ порциями до 10 минут (VLC можно закрывать свободно)
    local deadline = vlc.misc.mdate() + 600 * 1000000
    while vlc.misc.mdate() < deadline do
        local s = uread_text(ans)
        if s then
            uremove(ans)
            return trim((s:gsub("[\r\n]+$", "")))
        end
        vlc.misc.mwait(vlc.misc.mdate() + 300000) -- 0.3 c
    end
    return ""
end

-- Записывает folder= в конфиг, не трогая остальные ключи
-- (построчно и с точным ключом "folder=": паттерн "folder" без "="
-- цепляет и folder_sync!)
local function save_folder(path)
    local dir = cfg_dir_path()
    local cf = dir .. "\\" .. CONFIG_NAME
    local content = read_file_text(cf) or ""
    local out, replaced = {}, false
    for ln in content:gmatch("[^\r\n]*") do
        if not replaced and ln:match("^folder=") then
            out[#out + 1] = "folder=" .. path
            replaced = true
        else
            out[#out + 1] = ln
        end
    end
    if not replaced then out[#out + 1] = "folder=" .. path end
    content = table.concat(out, "\r\n")
    uwrite_text(cf, content)
    cfg.folder = path
    state.cfg_raw = content
    log_info("папка задана: " .. path)
end

local function ensure_folder()
    while trim(cfg.folder or "") == "" do
        local path, err = "", nil
        while true do
            path = ask_folder_dialog(err)
            if path == "" then break end          -- отмена/таймаут
            if folder_accessible(path) then break end
            err = "Папка не найдена: " .. path .. "."
        end
        -- путь могли задать и через окно настроек, пока диалог висел
        if trim(cfg.folder or "") ~= "" then return end
        if path ~= "" then
            save_folder(path)
        else
            log_info("путь не указан — спрошу снова через 5 минут "
                .. "(или задайте в окне: Вид → MV Mix — настройки)")
            sleep_us(300 * 1000000)
        end
    end
end

----------------------------------------------------------------------
-- Метаданные громкости (ReplayGain): подготовка при сборке плейлиста
----------------------------------------------------------------------
-- Теги пишутся ТОЛЬКО при сборке/пересборке плейлиста и только в файлы с
-- ПУСТЫМИ тегами (MP4/M4V/MOV); во время воспроизведения ничего не пишется.
-- Громкость меряет ffmpeg.exe (скрыто, через PowerShell — он без потерь
-- передаёт имена с любыми символами), одновременно до TAG_PARALLEL файлов;
-- теги записывает сам движок. Пока идёт разметка, сборка ждёт: рабочий
-- процесс (mvmix_tag.ps1) показывает окно прогресса с кнопкой «Стоп».
-- Громкость внутри клипа движок не трогает — поправку по тегам применяет VLC.
-- Клип — транспортный поток MPEG-TS под именем .mp4 (метки в такой файл не
-- записать) рабочий процесс сначала переконтейнирует в настоящий MP4
-- без потерь (mvmix_remux.ps1: проверки потоков и декодирования, оригинал —
-- в папку <папка клипов>_TS_оригиналы), затем меряет как обычно.
local TAG_PARALLEL   = 4
local TAG_TIMEOUT_US = 30 * 60 * 1000000   -- предельное время замера одного файла

local function tool_dir() return cfg_dir_path() .. "\\mvmix" end
local function work_dir() return cfg_dir_path() .. "\\mvmix_work" end

local function dir_exists(p)
    local ok, t = pcall(vlc.io.readdir, p)
    return ok and type(t) == "table"
end

local function ensure_dir(p)
    if dir_exists(p) then return true end
    -- Режим обязателен и задаётся СТРОКОЙ: vlc.io.mkdir(path, "0755") —
    -- без него каталог молча не создаётся. Родителя эта функция тоже не
    -- создаёт, поэтому проходим по уровням пути.
    local parts = {}
    for seg in (p:gsub("[\\/]+$", "") .. "\\"):gmatch("(.-)\\") do parts[#parts + 1] = seg end
    for i = 1, #parts do
        local cur = table.concat(parts, "\\", 1, i)
        if cur ~= "" and not dir_exists(cur) then pcall(vlc.io.mkdir, cur, "0755") end
    end
    return dir_exists(p)
end

local function ffmpeg_path()
    local p = tool_dir() .. "\\ffmpeg.exe"
    if uexists(p) then return p end
    return nil
end
M.ffmpeg_path = ffmpeg_path

-- Интегрированная громкость и истинный пик из вывода loudnorm
local function parse_loudnorm(text)
    if not text then return nil end
    local i = tonumber((text:match('"input_i"%s*:%s*"([%+%-]?[%d%.]+)"')))
    local tp = tonumber((text:match('"input_tp"%s*:%s*"([%+%-]?[%d%.]+)"')))
    if not i or not tp then return nil end
    return i, tp
end
M.parse_loudnorm = parse_loudnorm

local tagrun = nil

-- Пульс для окна прогресса: файл переписывается, пока идёт разметка
-- (по его отсутствию рабочий процесс понимает, что движок закончил)
local function tag_progress()
    if not tagrun then return end
    local cur = ""
    for _, r in ipairs(tagrun.running) do cur = r.rec.display end
    uwrite_text(work_dir() .. "\\progress.txt", string.format("%d\t%d\t%d\t%s",
        tagrun.done, tagrun.total, tagrun.failed, cur))
end

-- Теги по готовому замеру одного файла
local function tag_finish(r, err_text)
    local i, tp = parse_loudnorm(err_text)
    if not i then return false, "не удалось измерить громкость" end
    local gain, peak = rg_values_for(i, tp, cfg.target_lufs)
    local ok, werr = write_rg_tags(r.rec.path, gain, peak)
    if not ok then return false, werr end
    r.rec.rg = { gain_db = gain, peak = peak, lufs = i, tp = tp }
    return true
end

-- Причина неудачи для журнала — по выводу ffmpeg. Итоговые строки ffmpeg
-- («Error opening output files …») ничего не объясняют, поэтому берём
-- последнюю содержательную строку перед ними; известные случаи названы прямо.
local DIAG_SKIP = {
    "^Error opening output files", "^Error parsing options", "^Conversion failed",
    "^Error while opening encoder", "^Error initializing output stream",
    "^Error selecting an encoder", "^Could not find tag", "^To ignore this, add",
    "^At least one output file", "^Failed to set value",
}
local function diag_tail(text)
    text = tostring(text or "")
    if text:find("matches no streams", 1, true) then return " — в клипе нет звуковой дорожки" end
    if text:match('"input_i"%s*:%s*"%-inf"') then return " — в клипе полная тишина, громкость не измеряется" end
    local last
    for ln in text:gmatch("[^\r\n]+") do
        ln = trim(ln):gsub("%c", " ")
        ln = (ln:gsub("^%b[]%s*", ""))       -- без префикса «[модуль @ адрес] »
        if ln ~= "" and not ln:match("^[%]%}%{]*$") then   -- пустой хвост JSON не считается
            local generic = false
            for _, pat in ipairs(DIAG_SKIP) do
                if ln:match(pat) then generic = true break end
            end
            if not generic then last = ln end
        end
    end
    if not last then return "" end
    return " — " .. last:sub(-160)
end
M.diag_tail = diag_tail

-- Задание на замер: файл <stem>.txt с путём клипа (UTF-8 с BOM). Его берёт
-- рабочий процесс (mvmix_tag.ps1, один на всю разметку): он сам держит до
-- TAG_PARALLEL копий ffmpeg, показывает окно прогресса и пишет
-- <stem>.run / <stem>.err / <stem>.done. Путь клипа не проходит через
-- командную строку, поэтому любые символы в именах безопасны.
-- Клип — транспортный поток MPEG-TS: второй строкой задания идёт «remux»,
-- третьей — папка клипов; рабочий процесс сначала переконтейнирует его
-- (mvmix_remux.ps1) и пишет <stem>.rmx с новым путём оригинала, затем меряет.
local function measure_launch(r)
    for _, ext in ipairs({ ".txt", ".err", ".done", ".run", ".rmx", ".rmxinfo" }) do
        uremove(r.stem .. ext)
    end
    local text = "\239\187\191" .. r.rec.path .. "\r\n"
    if r.remux then text = text .. "remux\r\n" .. (cfg.folder:gsub("/", "\\")) .. "\r\n" end
    if not uwrite_text(r.stem .. ".txt", text) then
        return false, "не удалось записать задание"
    end
    return true
end

-- Рабочий процесс разметки (замер + окно прогресса)
local function launch_worker()
    return run_detached("mvmix_work\\tag.vbs", "\\vlc\\mvmix\\mvmix_tag.ps1", "mvmix_work")
end

-- Очистка рабочих файлов замеров (m1.txt/.err/.run/.done/.rmx…) в work-каталоге
local function purge_work()
    local names = list_dir(work_dir())
    if not names then return end
    for _, n in ipairs(names) do
        if n:match("^m%d+%.") then uremove(work_dir() .. "\\" .. n) end
    end
end

-- Заполняет очередь замеров: до TAG_PARALLEL заданий одновременно
local function tag_fill()
    while #tagrun.running < TAG_PARALLEL and tagrun.next <= #tagrun.list do
        local item = tagrun.list[tagrun.next]
        tagrun.next = tagrun.next + 1
        local r = { rec = item.rec, stem = work_dir() .. "\\m" .. tagrun.next,
                    started = vlc.misc.mdate(), remux = item.remux }
        local ok, err = measure_launch(r)
        if ok then
            tagrun.running[#tagrun.running + 1] = r   -- done посчитается по готовности
        else
            tagrun.failed = tagrun.failed + 1
            tagrun.done = tagrun.done + 1
            tagrun.failed_list[item.rec.lpath] = true
            log_warn("разметка: " .. item.rec.display .. " — " .. tostring(err))
        end
    end
end

-- Один такт ожидания: записать теги по готовым замерам, запустить
-- следующие, обновить прогресс. Возвращает true — всё сделано.
local function tag_collect()
    tag_progress()
    if not tagrun.cancelled and uexists(work_dir() .. "\\cancel.txt") then
        tagrun.cancelled = true
        tagrun.next = #tagrun.list + 1     -- новых замеров не запускаем
        log_info("разметка: остановлена — дождёмся уже запущенных замеров")
    end
    local i = 1
    while i <= #tagrun.running do
        local r = tagrun.running[i]
        local d = uread_text(r.stem .. ".done")
        if not r.taken and uexists(r.stem .. ".run") then r.taken = true end
        if r.remux and not r.remuxed and uexists(r.stem .. ".rmx") then
            -- рабочий процесс заменил MPEG-TS настоящим MP4 (клип ещё замеряется)
            r.remuxed = true
            local keep = trim(uread_text(r.stem .. ".rmx") or "")
            log_info("переконтейнирован MPEG-TS → MP4: " .. r.rec.display
                .. (keep ~= "" and (" — оригинал: " .. keep) or ""))
        end
        if not d and not r.taken and vlc.misc.mdate() - r.started > 15 * 1000000 then
            -- рабочий процесс не взял задание за 15 с: не запустился или умер
            r.started = vlc.misc.mdate()
            if (state.worker_restarts or 0) < 3 then
                state.worker_restarts = (state.worker_restarts or 0) + 1
                log_warn("разметка: рабочий процесс не отвечает — перезапуск")
                launch_worker()
            end
        end
        if not d and vlc.misc.mdate() - r.started > TAG_TIMEOUT_US then d = "таймаут" end
        if d then
            table.remove(tagrun.running, i)
            tagrun.done = tagrun.done + 1
            local d0 = trim(d)
            local out = uread_text(r.stem .. ".err") or ""
            local ok, err, tail = false, "ffmpeg: " .. d0, ""
            if d0 == "997" then
                -- транспортный поток не вышло переконтейнировать: клип не изменён
                local why = trim(out)
                if why == "" then why = "причина не записана" end
                err = "переконтейнирование MPEG-TS не удалось: " .. why
            else
                if d0 == "0" then ok, err = tag_finish(r, out) end
                -- таймаут: вывод ffmpeg обрывается на заголовке, причины там нет
                tail = (d0 == "0" or d0 ~= "таймаут") and diag_tail(out) or ""
            end
            if ok then
                tagrun.ok = tagrun.ok + 1
                log_info(string.format("размечен: %s — %+.2f дБ", r.rec.display, r.rec.rg.gain_db))
            else
                tagrun.failed = tagrun.failed + 1
                tagrun.failed_list[r.rec.lpath] = true
                log_warn("разметка: " .. r.rec.display .. " — " .. tostring(err) .. tail)
            end
            tag_progress()
        else
            i = i + 1
        end
    end
    tag_fill()
    return #tagrun.running == 0 and tagrun.next > #tagrun.list
end

-- Разметить список файлов (блокирующе, до конца). Возвращает:
-- ok, failed, cancelled. Не получившиеся файлы до конца сеанса не повторяются.
tag_files = function(list, reason)
    if #list == 0 then return 0, 0, false end
    if not ffmpeg_path() or not uexists(tool_dir() .. "\\mvmix_tag.ps1") then
        log_err("разметка невозможна: нет " .. tool_dir()
            .. "\\ffmpeg.exe или mvmix_tag.ps1 — установите MV Mix заново")
        return 0, 0, false
    end
    if not ensure_dir(work_dir()) then
        log_err("разметка: не удалось создать " .. work_dir())
        return 0, 0, false
    end
    purge_work()
    uremove(work_dir() .. "\\cancel.txt")
    uremove(work_dir() .. "\\finished.txt")
    tagrun = { list = list, next = 1, running = {}, done = 0, ok = 0, failed = 0,
               total = #list, cancelled = false, failed_list = {} }
    state.worker_restarts = 0
    tag_fill()                      -- первые задания уже ждут рабочего процесса
    tag_progress()
    if not launch_worker() then
        tagrun = nil
        log_err("разметка: не удалось запустить рабочий процесс")
        return 0, 0, false
    end
    log_info(string.format("подготовка плейлиста (%s): измеряется громкость %d файл(ов) без метаданных",
        reason, #list))
    local nremux = 0
    for _, item in ipairs(list) do if item.remux then nremux = nremux + 1 end end
    if nremux > 0 then
        log_info(string.format("из них MPEG-TS под видом MP4 — переконтейнируются в MP4: %d файл(ов), оригиналы — в %s",
            nremux, M.originals_dir_name()))
    end
    while not tag_collect() do
        vlc.misc.mwait(vlc.misc.mdate() + 250000)
        if not tagrun.cancelled and foreign_item_present() then
            -- пользователь открыл в VLC свой файл во время подготовки
            -- плейлиста: не мешаем — останавливаем разметку, соберём в другой раз
            uwrite_text(work_dir() .. "\\cancel.txt", "1")
        end
    end
    local t = tagrun
    tagrun = nil
    uwrite_text(work_dir() .. "\\finished.txt", string.format("%d\t%d\t%d", t.total, t.ok, t.failed))
    uwrite_text(cfg_dir_path() .. "\\mvmix_tag_result.txt",
        string.format("%s: размечено %d, ошибок %d (из %d)",
            t.cancelled and "остановлено" or "завершено", t.ok, t.failed, t.total))
    log_info(string.format("разметка %s: размечено %d, ошибок %d (из %d)",
        t.cancelled and "остановлена" or "завершена", t.ok, t.failed, t.total))
    purge_work()
    for lpath in pairs(t.failed_list) do state.tag_failed[lpath] = true end
    return t.ok, t.failed, t.cancelled
end

-- Форматы, в которые движок умеет записать метаданные громкости
-- (структура MP4/QuickTime); прочие видео в разметке не участвуют
local TAGGABLE_EXT = { mp4 = true, m4v = true, mov = true }

local function taggable(path)
    local ext = path:match("%.([^%.\\]+)$")
    return ext ~= nil and TAGGABLE_EXT[ext:lower()] == true
end
M.taggable = taggable

-- Транспортный поток MPEG-TS под именем .mp4/.mov/.m4v (так сохраняют
-- некоторые загрузчики): теги в него не записать, поэтому перед замером
-- движок отдаёт его на переконтейнирование. Признак — первые три 188-байтовых
-- пакета начинаются байтом синхронизации 0x47; в настоящем MP4/MOV первым
-- байтом лежит старший байт размера коробки (0x47 означал бы коробку > 1 Гб).
-- Сценарий переконтейнирования потом перепроверяет формат через ffmpeg.
local function is_mpeg_ts(path)
    local ok, head = pcall(function()
        local st = uopen(path, "rb")
        if not st then return "" end
        local h = st:read(188 * 3) or ""
        st:close()
        return h
    end)
    if not ok or type(head) ~= "string" or #head ~= 188 * 3 then return false end
    return head:byte(1) == 0x47 and head:byte(189) == 0x47 and head:byte(377) == 0x47
end
M.is_mpeg_ts = is_mpeg_ts

-- Папка для оригиналов переконтейнированных клипов (та же формула, что
-- в mvmix_remux.ps1): <родитель папки клипов>\<папка клипов>_TS_оригиналы
local function originals_dir_name()
    local root = cfg.folder:gsub("/", "\\"):gsub("[\\/]+$", "")
    local parent, leaf = root:match("^(.*)[\\/]([^\\/]+)$")
    if not leaf then return "<папка клипов>_TS_оригиналы" end
    return parent .. "\\" .. leaf .. "_TS_оригиналы"
end
M.originals_dir_name = originals_dir_name

-- Файлы с ПУСТЫМИ тегами (кандидаты на разметку) и счётчики
untagged_files = function(files)
    local list, tagged_n, taggable_n = {}, 0, 0
    for _, rec in ipairs(files) do
        if taggable(rec.path) then
            taggable_n = taggable_n + 1
            if read_rg_tags(rec.path) then
                tagged_n = tagged_n + 1
            elseif not state.tag_failed[rec.lpath] then
                local item = { rec = rec }
                if is_mpeg_ts(rec.path) then item.remux = true end
                list[#list + 1] = item
            end
        end
    end
    return list, tagged_n, taggable_n
end

-- В плейлисте есть чужой элемент (не из нашей папки) — например, пользователь
-- открыл свой файл, пока шла подготовка плейлиста
foreign_item_present = function()
    local prefix = norml(cfg.folder) .. "\\"
    for _, it in ipairs(pl_items()) do
        local p = decode_path(it.path)
        if not (p and norml(p):sub(1, #prefix) == prefix) then return true end
    end
    return false
end

----------------------------------------------------------------------
-- Синхронизация: убрать удалённое из хвоста, добавить новое
----------------------------------------------------------------------
local function sync_tail()
    local files = scan_folder(cfg.folder, cfg.recursive)
    if not files then return end
    local disk = {}
    for _, rec in ipairs(files) do disk[rec.lpath] = rec end

    local ch = pl_items()
    if #ch == 0 then return end
    local cur = pl_current_id()
    if not cur then return end
    local cur_idx = 0
    for i, it in ipairs(ch) do
        if it.id == cur then cur_idx = i break end
    end
    if cur_idx == 0 then return end

    local ours_prefix = norml(cfg.folder) .. "\\"
    local prefix, tail = {}, {} -- наши элементы: до текущего (вкл.) и после
    local in_playlist = {}
    for i, it in ipairs(ch) do
        local p = decode_path(it.path)
        if p and norml(p):sub(1, #ours_prefix) == ours_prefix then
            local lp = norml(p)
            in_playlist[lp] = true
            local rec = { id = it.id, lpath = lp, name = it.name }
            if i <= cur_idx then prefix[#prefix + 1] = rec
            else tail[#tail + 1] = rec end
        end
    end

    -- есть ли изменения, требующие пересборки хвоста?
    local tail_missing = false
    for _, r in ipairs(tail) do
        if not disk[r.lpath] then tail_missing = true break end
    end
    local additions = false
    for lp, _ in pairs(disk) do
        if not in_playlist[lp] then additions = true break end
    end
    if not tail_missing and not additions then return end

    -- recent: исполнители последних window наших элементов (включая текущий)
    local recent = {}
    for i = math.max(1, #prefix - cfg.window + 1), #prefix do
        local r = prefix[i]
        local rec = disk[r.lpath]
        local key = rec and rec.artist_key
        if not key then
            local a = parse_artist(tostring(r.name or ""))
            key = a and norm_key(a) or ("@" .. r.lpath)
        end
        recent[#recent + 1] = key
    end

    -- новый хвост: все файлы с диска, которых нет в проигранной части
    local played = {}
    for _, r in ipairs(prefix) do played[r.lpath] = true end
    local rest = {}
    for lp, rec in pairs(disk) do
        if not played[lp] then rest[#rest + 1] = rec end
    end

    local order, stats = spaced_shuffle(rest, cfg.window, recent)
    for _, r in ipairs(tail) do pcall(vlc.playlist.delete, r.id) end
    local batch = {}
    for i, rec in ipairs(order) do
        batch[i] = { path = rec.uri, name = rec.display }
    end
    if #batch > 0 then
        pcall(vlc.playlist.enqueue, batch)
        -- новые элементы хвоста — тоже наши (в плейлисте, кроме них,
        -- остались только элементы проигранной части)
        state.our_ids = state.our_ids or {}
        local known = {}
        for _, r in ipairs(prefix) do known[r.id] = true end
        for _, it in ipairs(pl_items()) do
            if not known[it.id] then state.our_ids[it.id] = true end
        end
    end
    log_info(string.format(
        "папка изменена: хвост пересобран (%d впереди, нарушений окна %d)",
        #order, stats.forced))
end

----------------------------------------------------------------------
-- Один шаг мониторинга
----------------------------------------------------------------------
-- Автоплейлист уступает дорогу файлу, который открыл пользователь
local HANDS_OFF = "открыт сторонний файл — автоплейлист не вмешивается и после него не включается"

-- В плейлисте есть хоть один элемент, поставленный не движком (или он пуст)
local function playlist_changed_by_user()
    local ch = pl_items()
    if #ch == 0 then return true end
    for _, it in ipairs(ch) do
        if not state.our_ids[it.id] then return true end
    end
    return false
end

local function step()
    local st = vlc.playlist.status()

    -- Движок управляет только клипами, которые сам поставил в плейлист.
    -- Файл, открытый вручную (перетащили клип, «Медиа → Открыть файл»),
    -- не трогаем — и после него автоплейлист не включается
    if st == "playing" or st == "paused" then
        local cur = pl_current_id()
        local ours = cur ~= nil and state.our_ids[cur] == true
        if ours and not state.owned then
            state.owned = true
            log_info("снова играет клип из автоплейлиста — продолжаю")
        elseif not ours and state.owned then
            state.owned = false
            log_info(HANDS_OFF)
        end
    elseif state.owned and playlist_changed_by_user() then
        -- плейлист очистили или в нём появился чужой элемент (пользователь
        -- открывает свой файл): остановка — не конец прохода, не пересобираем
        state.owned = false
        log_info(HANDS_OFF)
    end

    if not state.owned then
        -- явная команда «пересобрать» из окна настроек работает и здесь
        local marker = cfg_dir_path() .. "\\mvmix.reload"
        if uexists(marker) then
            uremove(marker)
            if trim(cfg.folder or "") == "" then
                ensure_folder()
            end
            full_rebuild("пересборка по команде из окна настроек")
        end
        return
    end
    check_config_changes()
    st = vlc.playlist.status()
    local now = vlc.misc.mdate()

    if st == "stopped" then
        -- путь не задан (сброшен в настройках) — ждём, пока его укажут;
        -- без этого гарда движок сыпал бы предупреждение каждый тик
        if trim(cfg.folder or "") == "" then return end
        if now >= state.grace_until then
            if cfg.restart_on_stop then
                full_rebuild("проход завершён / воспроизведение остановлено")
            else
                -- пересобираем только при естественном конце прохода:
                -- текущий элемент был последним в плейлисте
                local ch = pl_items()
                local cur = pl_current_id()
                if #ch > 0 and cur and ch[#ch].id == cur and not state.end_rebuilt then
                    state.end_rebuilt = true
                    full_rebuild("проход завершён")
                end
            end
        end
        return
    end

    state.end_rebuilt = false
    if cfg.folder_sync and (st == "playing" or st == "paused") then
        sync_tail()
    end
end

----------------------------------------------------------------------
-- Главный цикл
----------------------------------------------------------------------
----------------------------------------------------------------------
-- Самопроверка при старте: движок должен пережить обновление VLC в рамках
-- 3.x. Версию проверяем (на VLC 4 интерфейс Lua другой — там движок
-- просто останавливается, не мешая VLC), затем — наличие нужных функций.
-- Чего-то необязательного нет — отключаем эту возможность; нет основного
-- (плейлист, часы) — останавливаемся, а не сыплем ошибками в журнал.
----------------------------------------------------------------------
local CORE_API = {
    "misc.mdate", "misc.mwait",
    "playlist.get", "playlist.status", "playlist.enqueue", "playlist.clear", "playlist.current",
    "config.configdir",
}

local function api_has(name)
    local t = vlc
    for part in name:gmatch("[^.]+") do
        if type(t) ~= "table" then return false end
        t = t[part]
    end
    return type(t) == "function"
end

local function vlc_version()
    local ok, v = pcall(vlc.misc.version)
    return (ok and type(v) == "string" and v) or "?"
end

-- Возвращает true (можно работать), список замечаний или false, список
-- отсутствующего основного
local function self_check()
    local missing = {}
    for _, name in ipairs(CORE_API) do
        if not api_has(name) then missing[#missing + 1] = "vlc." .. name end
    end
    if #missing > 0 then return false, missing end
    local notes = {}
    if not (api_has("io.mkdir") and api_has("io.open")) then
        notes[#notes + 1] = "нет vlc.io — разметка громкости отключена"
    end
    if not (api_has("var.get") and api_has("var.set") and api_has("var.create")
            and api_has("object.libvlc")) then
        notes[#notes + 1] = "нет vlc.var — настройки экрана и громкости на сеанс не применяются"
    end
    return true, notes
end
M.self_check = self_check

----------------------------------------------------------------------
-- Поддерживаемая версия VLC: 3.0.24 или новее — но в рамках 3.x (на VLC 4
-- другой интерфейс Lua). Такое же условие — в установщике и окне настроек.
----------------------------------------------------------------------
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

local function run()
    if #pl_items() > 0 then
        -- VLC запущен с файлом, а не ярлыком «MV Mix»: не трогаем его,
        -- автоплейлист после него не включается
        state.owned = false
        log_info("в VLC открыт сторонний файл — автоплейлист не вмешивается "
            .. "и после него не включается (запуск — ярлыком «MV Mix»)")
    else
        if trim(cfg.folder or "") == "" then
            log_info("папка не задана — первичная настройка")
            ensure_folder()
        end
        full_rebuild("старт VLC")
    end

    while true do
        sleep_us(cfg.poll * 1000000)
        local sok, serr = pcall(step)
        if not sok then
            if tostring(serr):find("Interrupted", 1, true) then error(serr, 0) end
            state.step_err = (state.step_err or 0) + 1
            if state.step_err > 10 then
                -- устойчивый сбой (обычно — после обновления VLC): движок
                -- останавливается сам и возвращает VLC штатную громкость
                session_option("gain", 1.0)
                log_err("шаг мониторинга падает " .. state.step_err .. " раз подряд — "
                    .. "движок остановлен. VLC " .. vlc_version()
                    .. ": сообщите разработчику или переустановите MV Mix")
                return
            end
            log_err("шаг мониторинга: " .. tostring(serr))
        else
            state.step_err = 0
        end
    end
end

local function main()
    math.randomseed(os.time())
    math.random(); math.random(); math.random()

    local version = vlc_version()
    if not version:match("^3%.") then
        log_err("MV Mix 1.0.2 поддерживает VLC 3.x; обнаружен VLC «" .. version
            .. "» — движок не запущен, чтобы не мешать VLC")
        return
    end
    if not vlc_version_supported(version) then
        log_err("для MV Mix нужен VLC " .. VLC_MIN .. " или новее; обнаружен VLC «" .. version
            .. "» — движок не запущен. Обновите VLC")
        return
    end

    state.cfg_raw = load_config()
    local ok_check, notes = self_check()
    if not ok_check then
        log_err("VLC " .. version .. ": нет нужных функций Lua (" .. table.concat(notes, ", ")
            .. ") — движок не запущен. Обновите MV Mix")
        return
    end
    apply_screen_options()
    log_info("MV Mix 1.0.2 запущен (VLC " .. version .. ")")
    if #notes > 0 then
        log_warn("VLC " .. version .. ": " .. table.concat(notes, "; "))
    else
        log_info("самопроверка: все нужные функции VLC на месте")
    end

    -- даём VLC секунду на инициализацию
    vlc.misc.mwait(vlc.misc.mdate() + 1000000)

    -- При закрытии VLC mwait выбрасывает "Interrupted." — это нормальный
    -- выход: pcall ловит его на ЛЮБОЙ фазе (диалог, ожидание, монитор),
    -- скрипт завершается, поток интерфейса умирает, VLC закрывается чисто.
    local ok, err = pcall(run)
    if ok or tostring(err):find("Interrupted", 1, true) then
        log_dbg("интерфейс завершён вместе с VLC")
    else
        log_err("цикл прерван: " .. tostring(err))
    end
end

----------------------------------------------------------------------
-- Тестовый режим: test/check_order.lua делает dofile этого файла с
-- установленным глобальным MVMIX_TEST и получает таблицу M.
----------------------------------------------------------------------
if MVMIX_TEST then
    return M
end

main()
