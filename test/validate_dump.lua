-- validate_dump.lua — валидация дампов порядка из GUI-теста.
-- Запускается headless (см. gui-test.sh), читает test/full-order.txt.
MVMIX_TEST = true
local MM = dofile([[D:\Coding\PlayListVLS\mvmix.lua]])

local out = {}
local function w(s) out[#out + 1] = tostring(s) end
local failed = 0
local function check(name, cond, extra)
    if cond then w("  OK   " .. name .. (extra and ("  (" .. extra .. ")") or ""))
    else failed = failed + 1; w("  FAIL " .. name .. (extra and ("  (" .. extra .. ")") or "")) end
end

local function key_of(name)
    local a = MM.parse_artist(name)
    if not a then return "@" .. name end
    a = a:gsub("^%s+", ""):gsub("%s+$", ""):gsub("%s+", " ")
    return a:lower()
end

-- разбор full-order.txt на секции
local sections = {}
local cur
for line in io.lines([[D:\Coding\PlayListVLS\test\full-order.txt]]) do
    local n = line:match("^=== dump .* n=(%d+) ===$")
    if n then
        cur = { n = tonumber(n), names = {} }
        sections[#sections + 1] = cur
    elseif cur then
        cur.names[#cur.names + 1] = line
    end
end
check("прочитано секций дампа: 3", #sections == 3, "получено " .. #sections)

local function validate_window(names, window)
    local last, v = {}, 0
    for t, nm in ipairs(names) do
        local k = key_of(nm)
        if last[k] and (t - last[k]) < window then v = v + 1 end
        last[k] = t
    end
    return v
end

if #sections == 3 then
    local s1, s2, s3 = sections[1], sections[2], sections[3]

    -- Секция 1: стартовый порядок
    check("S1: 342 элемента", #s1.names == 342, "получено " .. #s1.names)
    check("S1: окно 10 без нарушений", validate_window(s1.names, 10) == 0)
    local uniq = {}
    for _, nm in ipairs(s1.names) do uniq[key_of(nm) .. "|" .. nm] = true end
    -- уникальность имён
    local cnt, dup = 0, false
    local seen = {}
    for _, nm in ipairs(s1.names) do
        if seen[nm] then dup = true end
        seen[nm] = true
        cnt = cnt + 1
    end
    check("S1: дубликатов нет", not dup)

    -- Секция 2: после добавления/удаления файлов
    check("S2: 342 элемента (342 +1 -1)", #s2.names == 342, "получено " .. #s2.names)
    -- VLC показывает элемент под именем из метаданных файла, поэтому
    -- копия "Клип без исполнителя" (тестовый ZZZ-файл) видна под именем
    -- оригинала: новый файл детектируем по числу вхождений имени
    local db1, db2, db3 = 0, 0, 0
    for _, nm in ipairs(s1.names) do if nm == "Клип без исполнителя" then db1 = db1 + 1 end end
    for _, nm in ipairs(s2.names) do if nm == "Клип без исполнителя" then db2 = db2 + 1 end end
    for _, nm in ipairs(s3.names) do if nm == "Клип без исполнителя" then db3 = db3 + 1 end end
    check("S2: новый файл добавлен (+1 копия)", db2 == db1 + 1, "Клип без исполнителя: " .. db1 .. " -> " .. db2)
    local deleted_name = io.open([[D:\Coding\PlayListVLS\test\deleted-name.txt]]):read("*l")
    local has_deleted = false
    for _, nm in ipairs(s2.names) do
        if nm == deleted_name then has_deleted = true end
    end
    check("S2: удалённый файл исчез из плейлиста", not has_deleted, "искали: " .. tostring(deleted_name))
    check("S2: окно 10 без нарушений", validate_window(s2.names, 10) == 0)

    -- Секция 3: после stop -> пересборка
    check("S3: 342 элемента", #s3.names == 342, "получено " .. #s3.names)
    local same_head = true
    for i = 1, 5 do
        if s1.names[i] ~= s3.names[i] then same_head = false end
    end
    check("S3: порядок пересобран (голова другая)", not same_head)
    check("S3: окно 10 без нарушений", validate_window(s3.names, 10) == 0)
    check("S3: новый файл на месте и после пересборки", db3 == db1 + 1, "Клип без исполнителя: " .. db3)
end

w(failed == 0 and "== ВАЛИДАЦИЯ ДАМПОВ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ ==" or ("== ВАЛИДАЦИЯ ДАМПОВ: ПРОВАЛОВ " .. failed .. " =="))
do
    local f = io.open([[D:\Coding\PlayListVLS\test\validate-dump-result.txt]], "wb")
    f:write(table.concat(out, "\n"))
    f:close()
end
pcall(vlc.misc.quit)
