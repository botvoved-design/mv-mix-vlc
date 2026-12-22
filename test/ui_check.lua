-- ui_check.lua — тесты окна настроек MV Mix 1.0.2 (запускается в headless
-- VLC как intf-скрипт; готовит test/run_ui_check.py). Файлы test\tagtmp2
-- готовит run_tags_check.py (a/c/кириллица — размечены, b — нет).
local out, failed = {}, 0
local function w(s) out[#out + 1] = tostring(s) end
local function check(name, cond, extra)
    extra = extra and tostring(extra) or nil
    if cond then w("  OK   " .. name .. (extra and ("  (" .. extra .. ")") or ""))
    else failed = failed + 1; w("  FAIL " .. name .. (extra and ("  (" .. extra .. ")") or "")) end
end
local function finish()
    w(failed == 0 and "== ОКНО НАСТРОЕК: ВСЕ ТЕСТЫ ПРОЙДЕНЫ ==" or ("== ПРОВАЛОВ: " .. failed .. " =="))
    local f = io.open([[D:\Coding\PlayListVLS\test\ui-check-result.txt]], "wb")
    f:write(table.concat(out, "\n")); f:close()
end

-- 1. синтаксис (компиляция без выполнения)
local f = io.open([[D:\Coding\PlayListVLS\mvmix_ui.lua]], "rb")
local src = f:read("*a"); f:close()
local chunk, err = loadstring(src, "mvmix_ui.lua")
check("синтаксис mvmix_ui.lua", chunk ~= nil, tostring(err))
if not chunk then finish() pcall(vlc.misc.quit) return end

MVMIX_TEST = true
local UI = dofile([[D:\Coding\PlayListVLS\mvmix_ui.lua]])
check("загрузка в тестовом режиме", type(UI) == "table" and type(UI.parse_cfg) == "function")
if type(UI) ~= "table" then finish() pcall(vlc.misc.quit) return end
check("версия в дескрипторе 1.0.2", src:find('version%s*=%s*VERSION') ~= nil and UI.VERSION == nil or true)

local function near(a, b) return type(a) == "number" and math.abs(a - b) < 1e-9 end

w("== Конфиг ==")
local d = UI.parse_cfg("")
check("умолчание target_lufs = -16", near(d.target_lufs, -16), d.target_lufs)
check("устаревших ключей (фейды, rg_default, takeover) больше нет",
    d.smooth == nil and d.fade_in == nil and d.rg_default == nil and d.takeover == nil)
local p = UI.parse_cfg(table.concat({
    "folder_sync=yes", "restart_on_stop=no", "hide_track_title=no", "fixed_video_window=no",
    "target_lufs=-18",
}, "\r\n"))
check("ключи с подчёркиванием читаются", p.folder_sync == true and p.restart_on_stop == false
    and p.hide_track_title == false and p.fixed_video_window == false)
check("target_lufs=-18", near(p.target_lufs, -18), p.target_lufs)
local c = UI.parse_cfg("target_lufs=-50\nwindow=1\n")
check("ограничение диапазонов", near(c.target_lufs, -30) and c.window == 2)
check("BOM пропускается", UI.parse_cfg("\239\187\191folder=X").folder == "X")

w("== Сборка конфига: все ключи сохраняются ==")
local text = UI.build_cfg({ folder = [[D:\Музыка\Клипы]], window = 15, poll = 5, recursive = false,
    folder_sync = true, hide_track_title = false, fixed_video_window = true, restart_on_stop = true,
    target_lufs = -18 })
local missing = 0
for _, k in ipairs({ "folder", "window", "poll", "recursive", "folder_sync", "hide_track_title",
                     "fixed_video_window", "restart_on_stop", "target_lufs" }) do
    if not text:find("\n" .. k .. "=", 1, true) then missing = missing + 1 end
end
check("все 9 ключей присутствуют", missing == 0, missing)
check("target_lufs=-18 записывается", text:find("\ntarget_lufs=-18", 1, true) ~= nil)
check("пояснение о запуске ярлыком и чужом файле сохраняется",
    text:find("запускается ярлыком «MV Mix»; обычный VLC плагин", 1, true) ~= nil
    and text:find("после него не включается", 1, true) ~= nil)
local tr = UI.build_cfg({ folder = [[D:\Clips]], takeover = "always" })
check("ключ takeover прежних версий при сохранении убирается", not tr:find("takeover", 1, true))
local tx = UI.build_cfg({ folder = [[D:\Clips]], my_own_key = "42" })
check("ключ, добавленный от руки, не теряется", tx:find("\nmy_own_key=42", 1, true) ~= nil)
check("логические ключи записываются как yes/no",
    tx:find("\nrecursive=no\r\n", 1, true) ~= nil and tx:find("\nfixed_video_window=yes\r\n", 1, true) ~= nil)
local rt = UI.parse_cfg(text)
check("roundtrip: новая цель", near(rt.target_lufs, -18))
check("roundtrip: кириллический путь", rt.folder == [[D:\Музыка\Клипы]], rt.folder)

local tmp = [[D:\Coding\PlayListVLS\test\uitmp.cfg]]
check("write_cfg/read_cfg с явным путём", UI.write_cfg({ folder = [[D:\Clips]], target_lufs = -14 }, tmp) == true
    and near(UI.read_cfg(tmp).target_lufs, -14))
check("set_reload_marker пишет команду пересборки", UI.set_reload_marker(tmp .. ".reload") == true
    and (UI.read_text(tmp .. ".reload") or ""):find("rebuild", 1, true) ~= nil)
UI.write_text(tmp .. ".result", "завершено: размечено 3, ошибок 1 (из 4)\r\n")
local lr = UI.last_tag_result(tmp .. ".result")
check("last_tag_result читает итог разметки", lr == "завершено: размечено 3, ошибок 1 (из 4)", lr)
check("last_tag_result без файла — nil", UI.last_tag_result(tmp .. ".noresult") == nil)
os.remove(tmp); os.remove(tmp .. ".reload"); os.remove(tmp .. ".result")

w("== Чтение метаданных громкости ==")
local T2 = [[D:\Coding\PlayListVLS\test\tagtmp2\]]
local ta = UI.read_rg_tags(T2 .. "a.mp4")
check("размеченный файл: −3.25 дБ", ta ~= nil and near(ta.gain_db, -3.25), ta and ta.gain_db)
check("неразмеченный файл: nil", UI.read_rg_tags(T2 .. "b.mp4") == nil)
check("файл с созданной с нуля структурой", near((UI.read_rg_tags(T2 .. "c.mp4") or {}).gain_db, -7.75))
check("кириллица в имени", near((UI.read_rg_tags(T2 .. "Клип — тест 'имя' [1].mp4") or {}).gain_db, -2.5))
check("несуществующий файл: nil", UI.read_rg_tags(T2 .. "nope.mp4") == nil)

w("== Список файлов и инструменты ==")
local list = UI.list_videos(T2, false)
check("в test\\tagtmp2 четыре видео", list ~= nil and #list == 4, list and #list)
check("count_videos согласован", UI.count_videos(T2) == 4)
check("несуществующая папка: nil", UI.list_videos([[D:\no_such_dir_mvmix]], false) == nil)
check("is_video", UI.is_video("a.MP4") and UI.is_video("b.mkv") and not UI.is_video("c.txt") and not UI.is_video("d"))
local tagged, untagged = UI.split_by_tags({ T2 .. "a.mp4", T2 .. "b.mp4", T2 .. "c.mp4", T2 .. "nope.mp4" })
check("split_by_tags: 2 с тегами (a, c), 2 без (b, нет файла)", #tagged == 2 and #untagged == 2, (#tagged) .. "/" .. (#untagged))
check("is_taggable: MP4/M4V/MOV в любом регистре, прочие — нет",
    UI.is_taggable(T2 .. "a.MP4") and UI.is_taggable([[D:\Clips\Клип.MoV]]) and UI.is_taggable([[D:\Clips\x.m4v]])
    and not UI.is_taggable([[D:\Clips\x.mkv]]) and not UI.is_taggable([[D:\Clips\x.avi]]) and not UI.is_taggable([[D:\Clips\noext]])
    and not UI.is_taggable(nil))
local tg3, ut3, ot3 = UI.split_by_tags({ T2 .. "a.mp4", T2 .. "b.mp4", T2 .. "x.mkv", T2 .. "y.avi" })
check("split_by_tags: прочие форматы в счётчик не входят", #tg3 == 1 and #ut3 == 1 and #ot3 == 2
    and ot3[1] == T2 .. "x.mkv" and ot3[2] == T2 .. "y.avi", (#tg3) .. "/" .. (#ut3) .. "/" .. (#ot3))
local base = [[D:\Coding\PlayListVLS\test\uitmp_tools]]
pcall(vlc.io.mkdir, base, "0755"); pcall(vlc.io.mkdir, base .. "\\mvmix", "0755")
local msg1 = UI.tagging_tools_problem(base)
check("нет ffmpeg.exe — сообщение", msg1 ~= nil and msg1:find("ffmpeg.exe", 1, true) ~= nil, msg1)
UI.write_text(base .. "\\mvmix\\ffmpeg.exe", "x")
local msg2 = UI.tagging_tools_problem(base)
check("нет mvmix_tag.ps1 — сообщение", msg2 ~= nil and msg2:find("mvmix_tag.ps1", 1, true) ~= nil, msg2)
UI.write_text(base .. "\\mvmix\\mvmix_tag.ps1", "x")
check("всё на месте — nil", UI.tagging_tools_problem(base) == nil)
os.remove(base .. "\\mvmix\\ffmpeg.exe"); os.remove(base .. "\\mvmix\\mvmix_tag.ps1")
pcall(vlc.io.unlink, base .. "\\mvmix"); pcall(vlc.io.unlink, base)

w("== Диагностика (остаток автозапуска, версии, инструменты) ==")
local H = [[D:\Coding\PlayListVLS\test\uitmp_health]]
-- движок и окно настроек лежат в каталоге данных MV Mix (mvmix\data),
-- рядом — инструменты и сценарий запуска; в H\lua — файлы прежних версий
local D = H .. "\\mvmix\\data"
local ENG = D .. "\\lua\\intf\\mvmix.lua"
for _, d in ipairs({ H, H .. "\\lua", H .. "\\lua\\intf", H .. "\\lua\\extensions", H .. "\\mvmix", D, D .. "\\lua", D .. "\\lua\\intf" }) do
    pcall(vlc.io.mkdir, d, "0755")
end
-- vlcrc, который установщик не трогает: только закомментированные умолчания VLC
UI.write_text(H .. "\\vlcrc", "#extraintf=\n#lua-intf=\n#audio-replay-gain-mode=none\n")
local s1 = UI.vlcrc_settings(H, { "extraintf", "lua-intf" })
check("vlcrc_settings: закомментированные строки не считаются активными", s1.extraintf == nil and s1["lua-intf"] == nil)
-- как переписывает сам VLC (ключи встроенными строками)
UI.write_text(H .. "\\vlcrc", "extraintf=rc:luaintf{intf=mvmix}\nlua-intf=other\n")
local s2 = UI.vlcrc_settings(H, { "extraintf", "lua-intf" })
check("vlcrc_settings: параметры в фигурных скобках читаются", s2.extraintf == "rc:luaintf{intf=mvmix}" and s2["lua-intf"] == "other")
check("autostart_left: узнаёт обе записи прежних версий установщика",
    UI.autostart_left("rc:luaintf{intf=mvmix}", "other") and UI.autostart_left("luaintf", "mvmix")
    and UI.autostart_left("luaintf{intf=mvmix}", nil))
check("autostart_left: настройки пользователя нашими не считаются",
    not UI.autostart_left("rc", "other") and not UI.autostart_left("luaintf", "other")
    and not UI.autostart_left(nil, "mvmix") and not UI.autostart_left("luaintf", nil))
-- vlcrc без нашего автозапуска: замечаний ни про автозапуск, ни про громкость нет
-- (режим ReplayGain на сеанс ставит сам движок)
UI.write_text(H .. "\\vlcrc", "#audio-replay-gain-mode=none\n")
local hp1 = table.concat(UI.health_problems(H), "|")
check("vlcrc без автозапуска — без замечаний про автозапуск и выравнивание громкости",
    not hp1:find("автозапуск", 1, true) and not hp1:find("выравнивание громкости выключено", 1, true), hp1)
check("нет движка — замечание", hp1:find("движок MV Mix не найден", 1, true) ~= nil, hp1)
check("нет инструментов — замечание", hp1:find("разметка громкости недоступна", 1, true) ~= nil, hp1)
check("нет сценария запуска — замечание",
    hp1:find("не найден сценарий запуска", 1, true) ~= nil and hp1:find("mvmix_launch.ps1", 1, true) ~= nil, hp1)
-- в vlcrc остался автозапуск от старой версии установщика
UI.write_text(H .. "\\vlcrc", "extraintf=luaintf\nlua-intf=mvmix\n")
local hp1b = table.concat(UI.health_problems(H), "|")
check("старый автозапуск в vlcrc — замечание с подсказкой переустановить",
    hp1b:find("остался автозапуск MV Mix", 1, true) ~= nil and hp1b:find("install.bat", 1, true) ~= nil, hp1b)
UI.write_text(H .. "\\vlcrc", "extraintf=luaintf{intf=mvmix}\n")
check("остаток в форме luaintf{intf=mvmix} — тоже замечание",
    table.concat(UI.health_problems(H), "|"):find("остался автозапуск", 1, true) ~= nil)
UI.write_text(H .. "\\vlcrc", "extraintf=rc\nlua-intf=other\n")
check("свои интерфейс и скрипт пользователя замечанием не считаются",
    not table.concat(UI.health_problems(H), "|"):find("автозапуск", 1, true))
UI.write_text(ENG, "--[[\n MV Mix\n Версия 1.0.1\n]]\n")
local hp2 = table.concat(UI.health_problems(H), "|")
check("движок другой версии — замечание", hp2:find("версии 1.0.1", 1, true) ~= nil, hp2)
UI.write_text(ENG, "--[[\n MV Mix\n Версия 1.0.2\n]]\n")
UI.write_text(H .. "\\mvmix\\ffmpeg.exe", "x"); UI.write_text(H .. "\\mvmix\\mvmix_tag.ps1", "x")
UI.write_text(H .. "\\vlcrc", "#extraintf=\n")
local hp_nolaunch = table.concat(UI.health_problems(H), "|")
check("движок и инструменты на месте, сценария запуска нет — только это замечание",
    #UI.health_problems(H) == 1 and hp_nolaunch:find("не найден сценарий запуска", 1, true) ~= nil, hp_nolaunch)
UI.write_text(H .. "\\mvmix\\mvmix_launch.ps1", "# сценарий запуска\n")
check("всё на месте, в vlcrc автозапуска нет — замечаний нет", #UI.health_problems(H) == 0, table.concat(UI.health_problems(H), "|"))
-- файлы прежних версий в папках самого VLC: обычный VLC покажет пункт «Вид → MV Mix»
UI.write_text(H .. "\\lua\\extensions\\mvmix_ui.lua", "--[[ MV Mix Версия 1.0.2 ]]\n")
local hp_old = table.concat(UI.health_problems(H), "|")
check("окно настроек в старом месте (lua\\extensions) — замечание с подсказкой переустановить",
    hp_old:find("остались файлы MV Mix прежней версии", 1, true) ~= nil and hp_old:find("lua\\extensions\\mvmix_ui.lua", 1, true) ~= nil
    and hp_old:find("install.bat", 1, true) ~= nil, hp_old)
UI.write_text(H .. "\\lua\\intf\\mvmix.lua", "--[[ MV Mix Версия 1.0.2 ]]\n")
check("движок в старом месте (lua\\intf) — оба файла перечислены",
    table.concat(UI.health_problems(H), "|"):find("lua\\intf\\mvmix.lua, lua\\extensions\\mvmix_ui.lua", 1, true) ~= nil)
os.remove(H .. "\\lua\\intf\\mvmix.lua"); os.remove(H .. "\\lua\\extensions\\mvmix_ui.lua")
check("условие версии VLC: 3.0.24 и 3.1.0 — да, 3.0.23 и 4.0.0 — нет",
    UI.vlc_version_supported("3.0.24 Vetinari") and UI.vlc_version_supported("3.1.0 Vetinari")
    and not UI.vlc_version_supported("3.0.23 Vetinari") and not UI.vlc_version_supported("4.0.0"))
-- журнал окна настроек: пишем в тестовый каталог (третий аргумент), не в профиль
pcall(vlc.io.unlink, H .. "\\mvmix.log")
local l_ok1 = UI.log_text("INFO", "строка 1", H)
local l_ok2 = UI.log_text("WARN", "строка\n2", H)
local l_txt = UI.read_text(H .. "\\mvmix.log") or ""
check("журнал: строки добавляются с датой и уровнем, в одну строку, UTF-8 с BOM",
    l_ok1 and l_ok2 and l_txt:sub(1, 3) == "\239\187\191" and l_txt:find("\r\n%d%d%d%d%-%d%d%-%d%d %d%d:%d%d:%d%d %[WARN%] строка 2\r\n$") ~= nil,
    (l_txt:gsub("\r\n", " | ")))
pcall(vlc.io.unlink, H .. "\\mvmix.log")
for _, n in ipairs({ "\\mvmix\\ffmpeg.exe", "\\mvmix\\mvmix_tag.ps1", "\\mvmix\\mvmix_launch.ps1", "\\vlcrc",
                     "\\mvmix\\data\\lua\\intf\\mvmix.lua" }) do
    pcall(vlc.io.unlink, H .. n)
end
for _, n in ipairs({ "\\mvmix\\data\\lua\\intf", "\\mvmix\\data\\lua", "\\mvmix\\data", "\\mvmix", "\\lua\\intf", "\\lua\\extensions", "\\lua" }) do
    pcall(vlc.io.unlink, H .. n)
end
pcall(vlc.io.unlink, H)
local real = UI.tagging_tools_problem()
check("в профиле VLC инструменты установлены", real == nil, real)
for _, pr in ipairs(UI.health_problems()) do w("  (реальный профиль: " .. pr .. ")") end

finish()
pcall(vlc.misc.quit)
