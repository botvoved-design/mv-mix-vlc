# MV Mix — сценарий ярлыка (v1.0.2)
# Открывает VLC с движком и пунктом меню «Вид — MV Mix». Оба лежат в своём
# каталоге данных (data рядом с этим файлом), и VLC видит его только через
# переменную окружения VLC_DATA_PATH, которую ставит этот сценарий.
# Обычный VLC (ярлык VLC, двойной щелчок по файлу) про каталог не знает:
# в нём нет ни движка, ни пункта в меню.
# Параметр --qt-continue=0 (никогда не начинать клип с прежнего места)
# тоже передаёт сценарий: целую переменную из Lua создать нельзя.
# Запуск: ярлык «MV Mix» или
#   powershell -NoProfile -ExecutionPolicy Bypass -File mvmix_launch.ps1 -Vlc "C:\Program Files\VideoLAN\VLC\vlc.exe"
# Параметры (для автоматической проверки):
#   -Silent   ошибки текстом в консоль и код возврата 1, без окна сообщения
param(
    [string]$Vlc = '', [switch]$Silent
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$tools  = $PSScriptRoot
$data   = Join-Path $tools 'data'
$engine = Join-Path $data 'lua\intf\mvmix.lua'

function Fail([string]$text) {
    if ($Silent) { Write-Output ('ОШИБКА: ' + $text); exit 1 }
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($text, 'MV Mix', [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Warning) | Out-Null
    exit 1
}

if (-not $Vlc -or -not (Test-Path -LiteralPath $Vlc)) {
    Fail ('Не найден VLC (' + $Vlc + '). Переустановите VLC и затем MV Mix (install.bat): ярлык помнит старое место VLC.')
}
if (-not (Test-Path -LiteralPath $engine)) {
    Fail ('Не найден файл MV Mix: ' + $engine + '. Запустите install.bat из папки MV Mix.')
}

# VLC читает путь из VLC_DATA_PATH в 8-битной кодировке: русские буквы в
# имени папки пользователя ему не понять (проверено на VLC 3.0.24). Тогда
# путь подменяем ссылкой-«junction» в папке Public (C:\Users\Public —
# латиницей всегда): ссылка ведёт на настоящий каталог, ничего не копируется.
# Имя ссылки — из адреса каталога данных: у каждого пользователя Windows своя.
if ($data -match '[^\x20-\x7E]') {
    $sha = [Security.Cryptography.SHA256]::Create()
    $id = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($data.ToLower())))).Replace('-', '').Substring(0, 8)
    $sha.Dispose()
    $link = $null
    foreach ($root in @($env:PUBLIC, $env:ProgramData)) {
        if ($root -and ($root -notmatch '[^\x20-\x7E]')) { $link = Join-Path $root ('MV-Mix-data-' + $id); break }
    }
    if (-not $link) {
        Fail ('Папка профиля Windows содержит нелатинские буквы (' + $data + '), и MV Mix не нашёл папки латиницей для ссылки. Напишите разработчику.')
    }
    $good = $false
    if (Test-Path -LiteralPath $link) {
        $item = Get-Item -LiteralPath $link -Force
        $good = (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) -and ((@($item.Target) -join '') -eq $data)
    }
    if (-not $good) {
        try {
            if (Test-Path -LiteralPath $link) { [IO.Directory]::Delete($link) }
            New-Item -ItemType Junction -Path $link -Target $data | Out-Null
        } catch { Fail ('Не удалось создать ссылку ' + $link + ': ' + $_.Exception.Message) }
    }
    $data = $link
}

$env:VLC_DATA_PATH = $data
Start-Process -FilePath $Vlc -ArgumentList '--qt-continue=0', '--extraintf', 'luaintf{intf=mvmix}'
