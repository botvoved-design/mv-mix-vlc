-- check_tags.lua — тесты движка MV Mix 1.0.2: метаданные ReplayGain в MP4,
-- значения поправок, кривые плавных переходов. Работает только с копиями
-- в test\tagtmp2 (их готовит run_tags_check.py). Запуск: headless VLC.
local out, failed = {}, 0
local function w(s) out[#out + 1] = tostring(s) end
local function check(name, cond, extra)
    extra = extra and tostring(extra) or nil
    if cond then w("  OK   " .. name .. (extra and ("  (" .. extra .. ")") or ""))
    else failed = failed + 1; w("  FAIL " .. name .. (extra and ("  (" .. extra .. ")") or "")) end
end
local function finish()
    w(failed == 0 and "== ТЕГИ: ВСЕ ТЕСТЫ ПРОЙДЕНЫ ==" or ("== ПРОВАЛОВ: " .. failed .. " =="))
    local f = io.open([[D:\Coding\PlayListVLS\test\tags-result.txt]], "wb")
    f:write(table.concat(out, "\n")); f:close()
end

MVMIX_TEST = true
local ok, MM = pcall(dofile, [[D:\Coding\PlayListVLS\mvmix.lua]])
check("mvmix.lua загружен", ok and type(MM) == "table" and type(MM.write_rg_tags) == "function")
if not ok then finish() pcall(vlc.misc.quit) return end

local T = [[D:\Coding\PlayListVLS\test\tagtmp2\]]
local function read_all(p)
    local k, s = pcall(vlc.io.open, p, "rb")
    if not (k and s) then return nil end
    local d = s:read("*a") or ""
    s:close()
    return d
end
local function rd32(s, i)
    local a, b, c, d = s:byte(i, i + 3)
    if not d then return nil end
    return a * 16777216 + b * 65536 + c * 256 + d
end
-- верхнеуровневые коробки файла: {off (0-индекс), size, hdr, type}
local function top_boxes(data)
    local res, p = {}, 1
    while p + 7 <= #data do
        local size, hdr, typ = rd32(data, p), 8, data:sub(p + 4, p + 7)
        if not size then break end
        if size == 1 then size, hdr = rd32(data, p + 12), 16 end
        if size == 0 then size = #data - p + 1 end
        if size < hdr then break end
        res[#res + 1] = { off = p - 1, size = size, hdr = hdr, type = typ }
        p = p + size
    end
    return res
end
local function find(list, typ)
    for _, b in ipairs(list) do if b.type == typ then return b end end
end
local function near(a, b, eps) return math.abs(a - b) <= (eps or 1e-6) end

----------------------------------------------------------------------
w("== Запись и чтение тегов (копия реального клипа, moov в конце) ==")
local A, B, C, CYR = T .. "a.mp4", T .. "b.mp4", T .. "c.mp4", T .. "Клип — тест 'имя' [1].mp4"
check("до записи тегов нет", MM.read_rg_tags(A) == nil)
local orig = read_all(B)
local ob = top_boxes(orig)
local moov_old, mdat_old = find(ob, "moov"), find(ob, "mdat")
check("в оригинале есть moov и mdat", moov_old ~= nil and mdat_old ~= nil)
check("в оригинале тегов нет", MM.read_rg_tags(B) == nil)

local okw, errw = MM.write_rg_tags(A, -6.5, 1.2)
check("write_rg_tags вернул true", okw == true, errw)
local tg = MM.read_rg_tags(A)
check("теги читаются обратно", tg ~= nil and near(tg.gain_db, -6.5, 0.005), tg and tg.gain_db)
check("пик читается", tg ~= nil and tg.peak ~= nil and near(tg.peak, 1.2, 1e-5), tg and tg.peak)

local now = read_all(A)
local nb = top_boxes(now)
local nmoov = 0
for _, b in ipairs(nb) do if b.type == "moov" then nmoov = nmoov + 1 end end
check("ровно один moov", nmoov == 1, nmoov)
check("последняя коробка файла — moov (дописан в конец)", nb[#nb].type == "moov", nb[#nb].type)
local grown = #now - #orig
check("файл вырос примерно на размер нового moov", grown > moov_old.size and grown < moov_old.size + 4000,
    string.format("+%d байт (старый moov %d)", grown, moov_old.size))
local old_box = nil
for _, b in ipairs(nb) do if b.off == moov_old.off then old_box = b end end
check("старый moov стал free того же размера", old_box ~= nil and old_box.type == "free" and old_box.size == moov_old.size,
    old_box and (old_box.type .. " " .. old_box.size))
local mdat_new = find(nb, "mdat")
check("mdat не сдвинулся и не изменился", mdat_new ~= nil and mdat_new.off == mdat_old.off and mdat_new.size == mdat_old.size)
check("данные mdat побайтно те же",
    now:sub(mdat_old.off + 1, mdat_old.off + mdat_old.size) == orig:sub(mdat_old.off + 1, mdat_old.off + mdat_old.size))
check("всё до старого moov не изменилось", now:sub(1, moov_old.off) == orig:sub(1, moov_old.off))
local mp = now:sub(nb[#nb].off + nb[#nb].hdr + 1)
local types = {}
for _, b in ipairs(MM.child_boxes(mp, 1, #mp)) do types[b.type] = true end
check("новый moov содержит mvhd/trak/udta", types.mvhd and types.trak and types.udta)

w("== Повторная запись: теги заменяются, а не дублируются ==")
check("вторая запись", MM.write_rg_tags(A, -3.25, 0.8) == true)
local tg2 = MM.read_rg_tags(A)
check("новое значение читается", tg2 ~= nil and near(tg2.gain_db, -3.25, 0.005), tg2 and tg2.gain_db)
local now2 = read_all(A)
local last2 = top_boxes(now2)[#top_boxes(now2)]
local pl2 = now2:sub(last2.off + last2.hdr + 1)
local _, cnt_up = pl2:gsub("REPLAYGAIN_TRACK_GAIN", "")
local _, cnt_lo = pl2:gsub("replaygain_track_gain", "")
check("заглавных атомов gain по одному", cnt_up == 1, cnt_up)
check("строчных атомов gain по одному", cnt_lo == 1, cnt_lo)

check("кириллица и спецсимволы в имени файла",
    MM.write_rg_tags(CYR, -2.5, 0.5) == true and near(MM.read_rg_tags(CYR).gain_db, -2.5, 0.005))
check("несуществующий файл — ошибка, не падение", MM.write_rg_tags(T .. "no_such.mp4", -1, 1) == nil)

w("== Файл без udta/meta (структура создаётся с нуля) ==")
check("в c.mp4 тегов нет", MM.read_rg_tags(C) == nil)
check("запись в файл без ilst", MM.write_rg_tags(C, -7.75, 0.9) == true)
local tc = MM.read_rg_tags(C)
check("теги читаются", tc ~= nil and near(tc.gain_db, -7.75, 0.005), tc and tc.gain_db)
local nowc = read_all(C)
local lc = top_boxes(nowc)[#top_boxes(nowc)]
local plc = nowc:sub(lc.off + lc.hdr + 1)
local _, hdlr = plc:gsub("hdlr", "")
local _, mdir = plc:gsub("mdir", "")
check("созданы hdlr и тип mdir", hdlr >= 1 and mdir == 1, "hdlr=" .. hdlr .. " mdir=" .. mdir)

w("== Значения поправок (rg_values_for) ==")
-- rg_values_for(громкость LUFS, истинный пик dBTP, цель) -> поправка, пик, применится
local g, p, ap = MM.rg_values_for(-22.75, -5.0, -16)
check("тихий клип: нужна прибавка +6.75 дБ", near(g, 6.75, 1e-9), g)
check("пик записывается с запасом +1 дБ", near(p, 10 ^ (-4 / 20), 1e-9), p)
check("тихий, но динамичный: прибавка ограничена пиком до +4 дБ", near(ap, 4.0, 1e-9) and ap < g, ap)
local g2, p2, ap2 = MM.rg_values_for(-15.0, 2.66, -16)
check("громкий клип: нужна поправка -1 дБ", near(g2, -1, 1e-9), g2)
check("пики не превысят потолок −1 dBTP", near(ap2, -20 * math.log10(p2), 1e-9) and ap2 < g2, ap2)
local g3, _, ap3 = MM.rg_values_for(-5.31, 2.66, -16)
check("очень громкий клип ослабляется целиком (−10.69)", near(g3, -10.69, 1e-9) and near(ap3, g3, 1e-9), ap3)

w("== parse_loudnorm / fmt_num ==")
local sample = '{\n\t"input_i" : "-9.23",\n\t"input_tp" : "+1.51",\n\t"input_lra" : "13.40",\n}\n'
local li, ltp = MM.parse_loudnorm(sample)
check("input_i", li == -9.23, li)
check("input_tp (со знаком плюс)", ltp == 1.51, ltp)
check("нет JSON — nil", MM.parse_loudnorm("nothing here") == nil and MM.parse_loudnorm(nil) == nil)
check("тишина (-inf) — nil", MM.parse_loudnorm('"input_i" : "-inf", "input_tp" : "-inf"') == nil)
check("fmt_num минус", MM.fmt_num("%+.2f", -6.5) == "-6.50", MM.fmt_num("%+.2f", -6.5))
check("fmt_num плюс", MM.fmt_num("%+.2f", 3) == "+3.00", MM.fmt_num("%+.2f", 3))
check("fmt_num ноль", MM.fmt_num("%+.2f", 0) == "+0.00", MM.fmt_num("%+.2f", 0))

w("== Условие версии VLC (3.0.24 или новее в рамках 3.x) ==")
check("3.0.24, 3.0.25, 3.1.0 поддерживаются",
    MM.vlc_version_supported("3.0.24 Vetinari") and MM.vlc_version_supported("3.0.25 Vetinari") and MM.vlc_version_supported("3.1.0 Vetinari"))
check("3.0.23, 3.0.2, VLC 4 и мусор — нет",
    not MM.vlc_version_supported("3.0.23 Vetinari") and not MM.vlc_version_supported("3.0.2 Vetinari")
    and not MM.vlc_version_supported("4.0.0") and not MM.vlc_version_supported("?") and not MM.vlc_version_supported(nil))

----------------------------------------------------------------------
w("== Собственный журнал плагина (mvmix.log) ==")
-- только чистые функции: сам файл движок пишет в свой каталог профиля
local lt = { year = 2026, month = 12, day = 5, hour = 13, min = 7, sec = 42 }
check("строка журнала: дата, уровень, сообщение в одну строку",
    MM.log_line("WARN", "разметка: клип.mp4\n— ошибка\t1", lt) == "2026-12-05 13:07:42 [WARN] разметка: клип.mp4 — ошибка 1",
    MM.log_line("WARN", "разметка: клип.mp4\n— ошибка\t1", lt))
check("текущая дата доступна", MM.log_line("INFO", "x"):match("^%d%d%d%d%-%d%d%-%d%d %d%d:%d%d:%d%d %[INFO%] x$") ~= nil,
    MM.log_line("INFO", "x"))
check("уровни и пустое сообщение", MM.log_line("ERROR", nil, lt) == "2026-12-05 13:07:42 [ERROR] "
    and MM.log_line("INFO", "дБ", lt):sub(-11) == "[INFO] дБ")
local lb = "\239\187\191"
local lshort = lb .. "2026-12-05 13:07:42 [INFO] a\r\n2026-12-05 13:07:43 [INFO] b\r\n"
check("короткий журнал не трогается", MM.log_trim(lshort, 300) == lshort and MM.log_trim("", 300) == "")
local lrows = {}
for i = 1, 100 do lrows[i] = string.format("2026-12-05 13:07:%02d [INFO] строка %d", i % 60, i) end
local lbig = lb .. table.concat(lrows, "\r\n") .. "\r\n"
local lcut = MM.log_trim(lbig, math.floor(#lbig * 3 / 4))   -- целое больше лимита, половина — меньше
check("длинный журнал: остаётся вторая половина строк с заметкой в начале",
    lcut:find("старые записи удалены", 1, true) ~= nil and lcut:find("строка 51\r\n", 1, true) ~= nil
    and not lcut:find("строка 50\r\n", 1, true) and not lcut:find("строка 1\r\n", 1, true)
    and lcut:find("строка 100\r\n", 1, true) ~= nil, (#lcut) .. " байт")
check("строка длиннее лимита режется по байтам",
    #MM.log_trim(lb .. string.rep("x", 5000), 200) <= 201, #MM.log_trim(lb .. string.rep("x", 5000), 200))
check("причина: нет звуковой дорожки", MM.diag_tail("Stream map '' matches no streams.\nError opening output files: Invalid argument")
    == " — в клипе нет звуковой дорожки")
check("причина: тишина", MM.diag_tail('"input_i" : "-inf",\n"input_tp" : "-inf"'):find("полная тишина", 1, true) ~= nil)
check("причина: последняя содержательная строка без итоговых «Error …»",
    MM.diag_tail("[mov,mp4 @ 000001f6] partial file\nError opening output files: Invalid argument\n") == " — partial file",
    MM.diag_tail("[mov,mp4 @ 000001f6] partial file\nError opening output files: Invalid argument\n"))
check("причина не найдена — пусто", MM.diag_tail(nil) == "" and MM.diag_tail("{}\n}\n") == "" and MM.diag_tail("Error opening output files: Invalid argument") == "")

----------------------------------------------------------------------
w("== Файл настроек: окно и движок пишут одинаковые пояснения ==")
-- окно при «Сохранить» не должно обеднять mvmix.cfg: его текст для значений
-- по умолчанию совпадает с файлом, который движок создаёт при первом запуске
local uok, UI = pcall(dofile, [[D:\Coding\PlayListVLS\mvmix_ui.lua]])
check("mvmix_ui.lua загружается рядом с движком", uok and type(UI) == "table" and type(UI.build_cfg) == "function")
if uok then
    local utext = UI.build_cfg({})
    check("текст окна для умолчаний = файл движка по умолчанию", utext == MM.default_cfg_text(),
        utext == MM.default_cfg_text() and "" or ("длины " .. #utext .. " и " .. #MM.default_cfg_text()))
end

----------------------------------------------------------------------
w("== Форматы для разметки (taggable) ==")
check("MP4/M4V/MOV размечаются", MM.taggable([[D:\Clips\a.mp4]]) and MM.taggable([[D:\Clips\B.M4V]]) and MM.taggable([[D:\Clips\c.Mov]]))
check("прочие — нет", not MM.taggable([[D:\Clips\a.mkv]]) and not MM.taggable([[D:\Clips\a.avi]]) and not MM.taggable([[D:\Clips\noext]]) and not MM.taggable(""))
check("ffmpeg.exe найден в профиле", MM.ffmpeg_path() ~= nil, MM.ffmpeg_path())

w("== MPEG-TS под видом MP4 (is_mpeg_ts) ==")
-- транспортный поток узнаётся по байту синхронизации 0x47 в начале каждого
-- из первых трёх 188-байтовых пакетов
local G, pkt = string.char(0x47), string.rep("x", 187)
local function mk(path, data) local f = io.open(path, "wb") f:write(data) f:close() return path end
local TSF = mk(T .. "ts_probe.mp4", G .. pkt .. G .. pkt .. G .. pkt .. string.rep("y", 300))
check("три пакета с 0x47 — транспортный поток", MM.is_mpeg_ts(TSF) == true)
check("настоящий MP4 — нет", MM.is_mpeg_ts(A) == false and MM.is_mpeg_ts(C) == false)
check("нет 0x47 в третьем пакете — нет", MM.is_mpeg_ts(mk(T .. "ts_probe2.mp4", G .. pkt .. G .. pkt .. "z" .. pkt .. string.rep("y", 300))) == false)
check("короче трёх пакетов — нет", MM.is_mpeg_ts(mk(T .. "ts_probe3.mp4", G .. pkt .. G .. pkt .. "y")) == false)
check("файла нет — нет", MM.is_mpeg_ts(T .. "нет такого.mp4") == false)
check("папка оригиналов называется строкой", type(MM.originals_dir_name()) == "string", MM.originals_dir_name())
-- пробные файлы убрать: в test\tagtmp2 окно настроек (ui_check.lua) ждёт ровно 4 видео
for _, n in ipairs({ "ts_probe.mp4", "ts_probe2.mp4", "ts_probe3.mp4" }) do os.remove(T .. n) end
check("пробные файлы убраны", MM.is_mpeg_ts(TSF) == false)

w("== Целостность структуры (child_boxes на реальном moov) ==")
local rb = top_boxes(now)
local rmoov = rb[#rb]
local rp = now:sub(rmoov.off + rmoov.hdr + 1, rmoov.off + rmoov.size)
local rc = MM.child_boxes(rp, 1, #rp)
local rtypes, total, gap = {}, 0, false
local expect = 1
for _, bx in ipairs(rc) do
    rtypes[bx.type] = true
    total = total + bx.size
    if bx.off ~= expect then gap = true end
    expect = bx.off + bx.size
end
check("дочерние коробки заполняют moov без дыр", (not gap) and total == #rp, string.format("%d / %d", total, #rp))
check("есть mvhd/trak/udta", rtypes.mvhd and rtypes.trak and rtypes.udta)

finish()
pcall(vlc.misc.quit)
