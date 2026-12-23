# MV Mix — переконтейнерирование клипа MPEG-TS в настоящий MP4 (v1.0.2)
# Некоторые загрузчики сохраняют транспортный поток MPEG-TS под именем .mp4.
# Метки громкости ReplayGain записываются только в MP4/MOV, поэтому такой клип
# движок сначала отдаёт сюда — при подготовке плейлиста, до замера громкости.
#
# Видео и звук переносятся без изменений (ffmpeg -c copy): меняется только
# контейнер, качество не страдает. Для каждого клипа:
#   1) переконтейнирование во временный файл <имя>.mvmix.part рядом с клипом;
#   2) проверки: те же потоки (кодек, разрешение, звук), то же число пакетов,
#      та же длительность (±1,5 с), полное декодирование без ошибок;
#   3) оригинал переносится в папку <папка клипов>_TS_оригиналы (рядом с папкой
#      клипов; для клипа из подпапки — в такую же подпапку), результат занимает
#      его имя. Имя занято — оригинал сохраняется с добавкой «(2)», «(3)»…
# Не прошедший проверки клип остаётся нетронутым.
#
# Запускается рабочим процессом разметки (mvmix_tag.ps1):
#   mvmix_remux.ps1 -Job <файл задания> -Info <файл результата>
# Файл задания (UTF-8 с BOM): строка 1 — путь клипа, строка 3 — папка клипов.
# В файл результата записывается причина неудачи либо новый путь оригинала.
# Код возврата: 0 — готово, 1 — клип не изменён. Рядом должен лежать ffmpeg.exe.
param(
    [string]$Job = '', [string]$Info = ''
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$ffmpeg = Join-Path $PSScriptRoot 'ffmpeg.exe'
$utf8 = New-Object Text.UTF8Encoding($false)
$DUR_TOL = 1.5          # секунд: в MPEG-TS длительность оценочная, в MP4 — точная

function Invoke-FF([string]$arguments) {
    # запуск ffmpeg без окна; возвращает код выхода и оба потока вывода
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $ffmpeg
    $psi.Arguments = $arguments
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardOutput = $true
    $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    [void]$p.Start()
    $errTask = $p.StandardError.ReadToEndAsync()
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $p.WaitForExit()
    $res = @{ code = $p.ExitCode; out = [string]$outTask.Result; err = [string]$errTask.Result }
    try { $p.Dispose() } catch {}
    return $res
}

function Get-MediaInfo([string]$path) {
    # Описание входа (stderr) и покадровые записи framecrc (stdout) за один запуск:
    # длительность, признаки потоков и число пакетов по каждому потоку
    $r = Invoke-FF ('-hide_banner -nostdin -i "' + $path + '" -map 0:v -map 0:a? -c copy -f framecrc -')
    if ($r.code -ne 0) { return $null }
    $counts = @{}
    foreach ($ln in ($r.out -split "`n")) {
        if ($ln -match '^(\d+)\s*,') { $k = $Matches[1]; $counts[$k] = [int]$counts[$k] + 1 }
    }
    $dur = $null
    $m = [regex]::Match($r.err, 'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)')
    if ($m.Success) {
        $dur = [int]$m.Groups[1].Value * 3600 + [int]$m.Groups[2].Value * 60 +
            [double]::Parse($m.Groups[3].Value, [Globalization.CultureInfo]::InvariantCulture)
    }
    $fmt = [regex]::Match($r.err, 'Input #\d+,\s*([^,\r\n]+)')      # формат контейнера по ffmpeg
    $sig = @()
    foreach ($m in [regex]::Matches($r.err, 'Stream #\d+:\d+(\[[^\]]*\])?(\([^)]*\))?: (Video|Audio):\s*([^\r\n]+)')) {
        $desc = $m.Groups[4].Value
        $codec = [regex]::Match($desc, '^(\S+)')
        if ($m.Groups[3].Value -eq 'Video') {
            $dims = [regex]::Match($desc, ',\s*(\d{2,5})x(\d{2,5})[\s,\]]')
            $sig += ('видео ' + $codec.Groups[1].Value + ' ' + $dims.Groups[1].Value + 'x' + $dims.Groups[2].Value)
        } else {
            $hz = [regex]::Match($desc, '(\d+) Hz')
            $layout = [regex]::Match($desc, 'Hz,\s*([^,]+)')
            $sig += ('звук ' + $codec.Groups[1].Value + ' ' + $hz.Groups[1].Value + ' Гц ' + $layout.Groups[1].Value.Trim())
        }
    }
    $cs = @()
    foreach ($k in ($counts.Keys | Sort-Object)) { $cs += ($k + '=' + $counts[$k]) }
    return @{ dur = $dur; fmt = $fmt.Groups[1].Value; sig = ($sig -join '; '); counts = ($cs -join ', ') }
}

function Get-FirstError([string]$text) {
    # первая строка вывода ffmpeg без префикса «[модуль @ адрес]»: в ней причина,
    # остальные строки — её следствия
    foreach ($ln in ($text -split "`n")) {
        $ln = ($ln -replace '^\[[^\]]+\]\s*', '').Trim()
        if ($ln -ne '') { return $ln }
    }
    return ''
}

function Test-MpegTs([string]$path) {
    # первые три 188-байтовых пакета начинаются с байта синхронизации 0x47
    $buf = New-Object byte[] (188 * 3)
    $fs = [IO.File]::OpenRead($path)
    $n = 0
    try {
        while ($n -lt $buf.Length) {
            $got = $fs.Read($buf, $n, $buf.Length - $n)
            if ($got -le 0) { break }
            $n += $got
        }
    } finally { $fs.Close() }
    return ($n -eq 188 * 3 -and $buf[0] -eq 0x47 -and $buf[188] -eq 0x47 -and $buf[376] -eq 0x47)
}

function Get-OriginalsDir([string]$src, [string]$root) {
    # <родитель папки клипов>\<папка клипов>_TS_оригиналы\<подпапка клипа> | $null
    $root = $root.TrimEnd([char]92, [char]47)
    if (-not $root -or -not $src.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) { return $null }
    $rel = (Split-Path -Parent $src).Substring($root.Length).TrimStart([char]92)
    $parent = Split-Path -Parent $root
    if (-not $parent) { return $null }        # папка клипов — корень диска
    $origs = Join-Path $parent ((Split-Path -Leaf $root) + '_TS_оригиналы')
    if ($rel) { $origs = Join-Path $origs $rel }
    return $origs
}

function Invoke-Remux([string]$src, [string]$root) {
    # Возвращает $null (готово) или причину неудачи; временный файл убирает
    $dir = Split-Path -Parent $src
    $name = Split-Path -Leaf $src
    $stem = [IO.Path]::GetFileNameWithoutExtension($name)
    $ext = [IO.Path]::GetExtension($name)
    $part = Join-Path $dir ($stem + '.mvmix.part')
    try {
        if (-not (Test-Path -LiteralPath $ffmpeg)) { return 'нет ffmpeg.exe рядом со сценарием' }
        if (-not (Test-MpegTs $src)) { return 'файл не похож на транспортный поток MPEG-TS' }
        $origs = Get-OriginalsDir $src $root
        if (-not $origs) { return 'не удалось определить папку для оригиналов (папка клипов — корень диска?)' }
        $a = Get-MediaInfo $src
        if (-not $a -or $null -eq $a.dur) { return 'ffmpeg не читает исходный файл' }
        # страховка от ложного срабатывания по байтам синхронизации: байты 0x47
        # через 188 могут случайно встретиться и в настоящем MP4
        if ($a.fmt -notlike 'mpegts*') { return ('это не MPEG-TS, а ' + $a.fmt + ' — файл не изменён') }
        $r = Invoke-FF ('-v error -nostdin -y -i "' + $src + '" -map 0:v -map 0:a? -c copy -map_metadata -1 -f mp4 "' + $part + '"')
        if ($r.code -ne 0 -or $r.err.Trim() -ne '') {
            return ('ffmpeg: ' + (Get-FirstError $r.err) + ' (код ' + $r.code + ')')
        }
        $b = Get-MediaInfo $part
        if (-not $b -or $null -eq $b.dur) { return 'ffmpeg не читает результат переконтейнирования' }
        $problems = @()
        if ($a.sig -ne $b.sig) { $problems += ('потоки различаются: ' + $a.sig + ' -> ' + $b.sig) }
        if ($a.counts -ne $b.counts) { $problems += ('число пакетов различается: ' + $a.counts + ' -> ' + $b.counts) }
        if ([Math]::Abs($a.dur - $b.dur) -gt $DUR_TOL) {
            $problems += ('длительность: {0:N2} -> {1:N2} с' -f $a.dur, $b.dur)
        }
        if ($problems.Count -gt 0) { return ($problems -join '; ') }
        $r = Invoke-FF ('-v error -nostdin -i "' + $part + '" -map 0:v -map 0:a? -f null -')   # полное декодирование
        if ($r.code -ne 0) {
            return ('декодирование результата: ' + (Get-FirstError $r.err) + ' (код ' + $r.code + ')')
        }
        # оригинал — в папку оригиналов, результат — под прежним именем
        if (-not (Test-Path -LiteralPath $origs)) { New-Item -ItemType Directory -Path $origs -Force | Out-Null }
        $keep = Join-Path $origs $name
        $i = 2
        while (Test-Path -LiteralPath $keep) { $keep = Join-Path $origs ($stem + ' (' + $i + ')' + $ext); $i++ }
        [IO.File]::Move($src, $keep)
        try { [IO.File]::Move($part, $src) } catch { [IO.File]::Move($keep, $src); throw }
        $script:kept = $keep
        return $null
    } catch {
        return ('сбой: ' + $_.Exception.Message)
    } finally {
        try { if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force } } catch {}
    }
}

$kept = ''
$why = 'не задан файл задания или файл результата'
if ($Job -and $Info) {
    $why = 'в задании нет пути клипа'
    try {
        $lines = @([IO.File]::ReadAllLines($Job, [Text.Encoding]::UTF8) |
            ForEach-Object { $_.Trim([char]0xFEFF).Trim() })
        $src = ''; if ($lines.Count -ge 1) { $src = $lines[0] }
        $root = ''; if ($lines.Count -ge 3) { $root = $lines[2] }
        if ($src.Length -ge 4) {
            if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { $why = 'нет файла: ' + $src }
            else { $why = Invoke-Remux $src $root }
        }
    } catch { $why = 'сбой: ' + $_.Exception.Message }
}
try { [IO.File]::WriteAllText($Info, [string]$kept + [string]$why, $utf8) } catch {}
if ($kept) { exit 0 }
exit 1
