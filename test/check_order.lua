-- check_order.lua — тест алгоритмов MV Mix (запускается как intf-скрипт
-- в headless VLC; см. test/run-checks.sh). Удаляется после разработки.
local out = {}
local function w(s)
    out[#out + 1] = tostring(s)
    pcall(vlc.msg.err, "[MVMIXTEST] " .. tostring(s))
end

-- прогресс-метки в файл: msg_err из intf не попадает в лог VLC,
-- а io.open работает (проверено пробником mvmix_step)
local function mark(name)
    pcall(function()
        local f = io.open([[D:\Coding\PlayListVLS\test\check-progress.txt]], "a")
        f:write(os.date("%H:%M:%S") .. " " .. name .. "\n")
        f:close()
    end)
end
mark("script loaded")

local failed = 0
local function check(name, cond, extra)
    if cond then
        w("  OK   " .. name .. (extra and ("  (" .. extra .. ")") or ""))
    else
        failed = failed + 1
        w("  FAIL " .. name .. (extra and ("  (" .. extra .. ")") or ""))
    end
end

-- Загружаем тестируемый модуль
MVMIX_TEST = true
local MM = dofile([[D:\Coding\PlayListVLS\mvmix.lua]])
mark("mvmix.lua loaded, MM=" .. type(MM))
check("mvmix.lua загружен в тестовом режиме", type(MM) == "table" and type(MM.spaced_shuffle) == "function")

----------------------------------------------------------------------
-- 1. Парсер исполнителя
----------------------------------------------------------------------
w("== parse_artist ==")
local function norm(s) return s and (s:gsub("^%s+", ""):gsub("%s+$", "")) or nil end
check("обычный дефис",            norm(MM.parse_artist("AC DC - Back In Black (Official 4K Video)")) == "AC DC")
check("среднее тире",             norm(MM.parse_artist("Iron Maiden – The Writing On The Wall")) == "Iron Maiden")
check("двойные пробелы",          norm(MM.parse_artist("BLACK SABBATH -  Paranoid  (Official Video)")) == "BLACK SABBATH")
check("feat в исполнителе",       norm(MM.parse_artist("HÄMATOM feat. Hansi Kürsch - I want it all")) == "HÄMATOM feat. Hansi Kürsch")
check("без тире -> nil",          MM.parse_artist("Beyond the Pale (BBC Radio One in Concert 1974)") == nil)
check("1969 Shocking Blue -> nil", MM.parse_artist("1969 Shocking Blue Long and Lonesome Road first video with Mariska Veres") == nil)
check("пустой исполнитель -> nil", MM.parse_artist("- просто название") == nil)
check("пробелы до/после",         norm(MM.parse_artist("  Accept - Balls To The Wall ")) == "Accept")

----------------------------------------------------------------------
-- 2. Скан реальной папки
----------------------------------------------------------------------
w("== scan_folder(реальная папка этой машины) ==")
-- Папка реальных клипов — в test\local_paths.txt (в репозитории его нет,
-- см. local_paths.example.txt); нет файла — раздел пропускается
local real_dir
do
    local lf = io.open([[D:\Coding\PlayListVLS\test\local_paths.txt]], "rb")
    if lf then
        for ln in lf:lines() do real_dir = real_dir or ln:match("^clips=(.+)") end
        lf:close()
    end
end
local files = real_dir and MM.scan_folder(real_dir, false) or nil
check("папка отсканирована", real_dir == nil or files ~= nil)
if files then
    local unparsed = 0
    for _, r in ipairs(files) do if r.unparsed then unparsed = unparsed + 1 end end
    check("343 файла", #files == 343, "получено " .. #files)
    -- 32 подтверждено кросс-проверкой (grep -vP '[\-–—][ \t]'); парсер
    -- дополнительно распознаёт файлы с en/em-dash, поэтому 32, а не 34
    check("не распознано 32 (кросс-проверка grep)", unparsed == 32, "получено " .. unparsed)
    -- все uri построены
    local uri_ok = true
    for _, r in ipairs(files) do if not r.uri then uri_ok = false break end end
    check("uri построены для всех", uri_ok)
    -- ключи исполнителей регистронезависимы: blind guardian == Blind Guardian
    local keys = {}
    for _, r in ipairs(files) do keys[r.artist_key] = true end
    check("BLIND GUARDIAN схлопнут в один ключ", keys["blind guardian"] == true)
end

----------------------------------------------------------------------
-- 3. Перемешивание: правило окна на реальной папке (5 прогонов)
----------------------------------------------------------------------
w("== spaced_shuffle: реальная папка, window=10 ==")
local function validate_window(order, window, recent)
    local last = {}
    if recent then
        local t0 = -#recent
        for i, k in ipairs(recent) do last[k] = t0 + i - 1 end
    end
    local v = 0
    for t, it in ipairs(order) do
        local lp = last[it.artist_key]
        if lp and (t - 1) - lp < window then v = v + 1 end
        last[it.artist_key] = t - 1
    end
    return v
end

if files then
    local all_unique, no_violation, different = true, true, false
    local first_order_sig = nil
    for run = 1, 5 do
        local order, stats = MM.spaced_shuffle(files, 10, nil)
        -- все файлы ровно по одному разу
        local seen, cnt = {}, 0
        for _, it in ipairs(order) do
            if seen[it.lpath] then all_unique = false end
            if not seen[it.lpath] then cnt = cnt + 1 end
            seen[it.lpath] = true
        end
        if cnt ~= #files or #order ~= #files then all_unique = false end
        if validate_window(order, 10, nil) > 0 then no_violation = false end
        if stats.forced > 0 then no_violation = false end
        -- подпись первых 20 позиций — для проверки случайности
        local sig = {}
        for i = 1, math.min(20, #order) do sig[#sig + 1] = order[i].lpath end
        sig = table.concat(sig, "|")
        if first_order_sig == nil then first_order_sig = sig
        elseif sig ~= first_order_sig then different = true end
    end
    check("все файлы входят по одному разу", all_unique)
    check("окно 10 без нарушений (5 прогонов)", no_violation)
    check("порядки различаются между прогонами", different)
end

----------------------------------------------------------------------
-- 4. Recent-связка: тот же исполнитель не раньше window-позиции
----------------------------------------------------------------------
w("== spaced_shuffle: recent ==")
do
    -- X×5 (не перегружаем), 20 исполнителей по 3 = 60; window=10
    local items = {}
    for i = 1, 5 do items[#items + 1] = { lpath = "x" .. i, artist_key = "X" } end
    for g = 1, 20 do
        for i = 1, 3 do items[#items + 1] = { lpath = "g" .. g .. "_" .. i, artist_key = "G" .. g } end
    end
    local ok_recent = true
    for run = 1, 5 do
        local recent = { "Y1", "Y2", "X" } -- X играл последним
        local order, stats = MM.spaced_shuffle(items, 10, recent)
        if validate_window(order, 10, recent) > 0 then ok_recent = false end
        -- первый X не раньше 10-й позиции (виртуальная позиция -1 + окно 10)
        local firstX
        for t, it in ipairs(order) do
            if it.artist_key == "X" and not firstX then firstX = t end
        end
        if firstX and firstX < 10 then ok_recent = false end
        if stats.forced > 0 then ok_recent = false end
    end
    check("recent удерживает дистанцию на стыке", ok_recent)
end

----------------------------------------------------------------------
-- 5. Невыполнимое ограничение: максимально разводим
----------------------------------------------------------------------
w("== spaced_shuffle: перегруз одним исполнителем ==")
do
    -- A x15, B/C/D по 5, всего 30, window=10 — невыполнимо (максимум A = 3).
    -- Ожидаем: окно сужается до W_eff = floor(29/14) = 2, максимальное
    -- РАВНОМЕРНОЕ разведение (A через одного), без соседних повторов.
    local items = {}
    for i = 1, 15 do items[#items + 1] = { lpath = "a" .. i, artist_key = "A" } end
    for _, g in ipairs({ "B", "C", "D" }) do
        for i = 1, 5 do items[#items + 1] = { lpath = g .. i, artist_key = g } end
    end
    local order, stats = MM.spaced_shuffle(items, 10, nil)
    check("окно сужено до 2", stats.window_eff == 2, "window_eff=" .. tostring(stats.window_eff))
    -- не должно быть соседних одинаковых исполнителей
    local adjacent = 0
    for i = 2, #order do
        if order[i].artist_key == order[i - 1].artist_key then adjacent = adjacent + 1 end
    end
    check("нет соседних повторов исполнителя", adjacent == 0, "соседств " .. adjacent)
    -- минимальная дистанция между клипами A >= 2
    local min_gap_a, last_a = math.huge, nil
    for t, it in ipairs(order) do
        if it.artist_key == "A" then
            if last_a and (t - last_a) < min_gap_a then min_gap_a = t - last_a end
            last_a = t
        end
    end
    check("мин. дистанция A >= 2", min_gap_a >= 2, "мин.=" .. min_gap_a)
    -- нарушений запрос-окна неизбежны >= 12 (15-3)
    check("нарушений окна не меньше минимума", stats.forced >= 12, "forced=" .. stats.forced)
    check("все 30 файлов в порядке", #order == 30)
end

----------------------------------------------------------------------
-- Итог
----------------------------------------------------------------------
mark("all sections done, failed=" .. failed)
w(failed == 0 and "== ВСЕ ТЕСТЫ ПРОЙДЕНЫ ==" or ("== ПРОВАЛОВ: " .. failed .. " =="))
pcall(function()
    local f = io.open([[D:\Coding\PlayListVLS\test\check-order-result.txt]], "wb")
    f:write(table.concat(out, "\n"))
    f:close()
end)
pcall(vlc.misc.quit)
