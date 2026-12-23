# MV Mix — установщик с окном (v1.0.2)
# Окно не закрывается само: в нём виден каждый шаг, полоса прогресса и журнал;
# после установки остаются кнопки «Запустить VLC» и «Закрыть».
# Запуск: install.bat (двойной щелчок) или
#   powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1
# Параметры (для автоматической проверки без окон):
#   -Silent            без окна: те же шаги текстом в консоль, код возврата 0/1
#   -AppData <каталог> ставить не в %APPDATA%
#   -Desktop <каталог> папка «Рабочий стол» для ярлыка
#   -VlcExe <путь>     где vlc.exe (иначе реестр и Program Files)
#   -SelfTest          открыть окно за пределами экрана, нажать «Установить»,
#                      дождаться конца и записать состояние элементов управления
#                      в файл -ReportFile
param(
    [switch]$Silent, [switch]$SelfTest,
    [string]$AppData = '', [string]$Desktop = '', [string]$VlcExe = '', [string]$ReportFile = ''
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}   # читаемый вывод в -Silent
$Version = '1.0.2'
# Ярлык ведёт не на vlc.exe, а на сценарий запуска mvmix_launch.ps1: тот
# открывает VLC с каталогом данных MV Mix (mvmix\data). Движок и пункт меню
# «Вид — MV Mix» лежат в этом каталоге, и VLC видит его только при запуске
# ярлыком — независимо от настроек VLC: установщик в vlcrc ничего не пишет,
# обычный VLC не трогает
$Here    = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($AppData) { $env:APPDATA = $AppData }          # проверки: всё кладём в указанный каталог
$script:LastError = ''

# ------------------------------------------------------------------- шаги установки
function Find-Vlc {
    if ($VlcExe) { if (Test-Path -LiteralPath $VlcExe) { return $VlcExe } else { return $null } }
    $c = @()
    foreach ($k in 'HKLM:\SOFTWARE\VideoLAN\VLC', 'HKLM:\SOFTWARE\WOW6432Node\VideoLAN\VLC', 'HKCU:\SOFTWARE\VideoLAN\VLC') {
        try { $d = (Get-ItemProperty -Path $k -ErrorAction Stop).InstallDir; if ($d) { $c += (Join-Path $d 'vlc.exe') } } catch {}
    }
    $c += (Join-Path $env:ProgramFiles 'VideoLAN\VLC\vlc.exe')
    if (${env:ProgramFiles(x86)}) { $c += (Join-Path ${env:ProgramFiles(x86)} 'VideoLAN\VLC\vlc.exe') }
    foreach ($p in $c) { if (Test-Path -LiteralPath $p) { return $p } }
    return $null
}
function Get-VlcVersion([string]$exe) {
    try { $v = (Get-Item -LiteralPath $exe).VersionInfo; return ('{0}.{1}.{2}' -f $v.FileMajorPart, $v.FileMinorPart, $v.FileBuildPart) } catch { return '' }
}
# MV Mix рассчитан на VLC 3.0.24 или новее — но в рамках 3.x
# (такое же условие — в движке и окне настроек)
function Test-VlcVersion([string]$ver) {
    if ($ver -notmatch '^3\.(\d+)\.(\d+)') { return $false }
    return ([int]$Matches[1] -gt 0) -or ([int]$Matches[2] -ge 24)
}
function Test-VlcRunning { return [bool](Get-Process -Name vlc -ErrorAction SilentlyContinue) }

function Copy-Chunked([string]$src, [string]$dst, [double]$from, [double]$to, [string]$what) {
    $in = [IO.File]::OpenRead($src); $out = [IO.File]::Create($dst)
    try {
        $buf = New-Object byte[] (8MB); $total = [Math]::Max($in.Length, 1); $done = 0
        while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
            $out.Write($buf, 0, $n); $done += $n
            Set-Progress ($from + ($to - $from) * $done / $total) ('Копирую ' + $what + ' — ' + [int](100 * $done / $total) + '%')
        }
    } finally { $in.Close(); $out.Close() }
}

function Invoke-Setup([string]$mode) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'powershell.exe'
    $psi.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $Here 'mvmix_setup.ps1') + '" -Mode ' + $mode
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $o = $p.StandardOutput.ReadToEnd(); $e = $p.StandardError.ReadToEnd()
    $p.WaitForExit()
    return @($p.ExitCode, $o, $e)
}

function New-Shortcut([string]$exe, [string]$launcher, [string]$dir) {
    $sh = New-Object -ComObject WScript.Shell
    $s = $sh.CreateShortcut((Join-Path $dir 'MV Mix.lnk'))
    $s.TargetPath = Join-Path $PSHome 'powershell.exe'
    $s.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $launcher + '" -Vlc "' + $exe + '"'
    $s.WindowStyle = 7              # свернуто: окно PowerShell закрывается через секунду
    $s.WorkingDirectory = Split-Path -Parent $exe
    $s.IconLocation = $exe + ',0'
    $s.Description = 'VLC с автоплейлистом MV Mix'
    $s.Save()
}

# Кнопка «Запустить VLC» — тот же сценарий, без окна PowerShell
function Start-MvMix([string]$exe, [string]$launcher) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = Join-Path $PSHome 'powershell.exe'
    $psi.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $launcher + '" -Vlc "' + $exe + '"'
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    [void][System.Diagnostics.Process]::Start($psi)
}

# Установка/удаление. Возвращает 0 (успех) или 1 (ошибка в $script:LastError).
# Ходы сообщают через Set-Progress / Report (окно или консоль).
function Invoke-Install([bool]$shortcut) {
    # Каталог данных MV Mix: движок и окно настроек лежат здесь, а не в
    # lua\intf и lua\extensions профиля VLC — их видит только VLC, запущенный
    # ярлыком «MV Mix» (сценарий запуска задаёт VLC_DATA_PATH)
    $vlcDir = Join-Path $env:APPDATA 'vlc'
    $tools = Join-Path $vlcDir 'mvmix'
    $data = Join-Path $tools 'data'
    $intf = Join-Path $data 'lua\intf'; $ext = Join-Path $data 'lua\extensions'
    $launcher = Join-Path $tools 'mvmix_launch.ps1'
    Set-Progress 2 'Ищу VLC...'
    $exe = Find-Vlc
    if ($exe) {
        $ver = Get-VlcVersion $exe
        Report ('VLC ' + $ver + ': ' + $exe)
        if ($ver -and -not (Test-VlcVersion $ver)) {
            $script:LastError = 'MV Mix ' + $Version + ' рассчитан на VLC 3.0.24 или новее (в рамках 3.x), а найден VLC ' + $ver + '. Обновите VLC (vlc-3.0.24-win64.exe в папке MV Mix) и повторите установку.'
            return 1
        }
        if (-not $ver) { Report 'ВНИМАНИЕ: не удалось прочитать версию VLC — MV Mix рассчитан на 3.0.24 или новее (в рамках 3.x)' }
    } else {
        Report 'VLC не найден: установите VLC 3.x (vlc-3.0.24-win64.exe в этой папке), затем запустите установку ещё раз — появится ярлык «MV Mix».'
    }
    if (Test-VlcRunning) {
        $script:LastError = 'VLC запущен. Закройте его и нажмите «Установить» ещё раз (VLC перезаписывает свои настройки при выходе).'
        return 1
    }
    foreach ($f in 'mvmix.lua', 'mvmix_ui.lua', 'mvmix_launch.ps1', 'mvmix_setup.ps1') {
        if (-not (Test-Path -LiteralPath (Join-Path $Here $f))) {
            $script:LastError = 'Не найден ' + $f + ' рядом с установщиком. Распакуйте папку MV Mix целиком.'
            return 1
        }
    }
    Set-Progress 8 'Готовлю каталоги...'
    foreach ($d in $intf, $ext, $tools) { if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null } }
    # файлы прежних версий из папок самого VLC: с ними обычный VLC показал бы
    # пункт «Вид — MV Mix» и смог бы запустить движок
    foreach ($old in (Join-Path $vlcDir 'lua\intf\mvmix.lua'), (Join-Path $vlcDir 'lua\extensions\mvmix_ui.lua'),
                      (Join-Path $vlcDir 'lua\extensions\mvmix_playlist.lua')) {
        if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Force; Report ('Убран файл прежней версии: ' + $old) }
    }
    Set-Progress 14 'Устанавливаю движок...'
    Copy-Item -LiteralPath (Join-Path $Here 'mvmix.lua') -Destination (Join-Path $intf 'mvmix.lua') -Force
    Report ('Движок: ' + (Join-Path $intf 'mvmix.lua'))
    Set-Progress 22 'Устанавливаю окно настроек...'
    Copy-Item -LiteralPath (Join-Path $Here 'mvmix_ui.lua') -Destination (Join-Path $ext 'mvmix_ui.lua') -Force
    Report ('Окно настроек: ' + (Join-Path $ext 'mvmix_ui.lua') + '  (в VLC, запущенном ярлыком: Вид — MV Mix)')
    Copy-Item -LiteralPath (Join-Path $Here 'mvmix_launch.ps1') -Destination $launcher -Force
    Report ('Сценарий запуска: ' + $launcher)
    Set-Progress 30 'Инструменты выравнивания громкости...'
    # служебные файлы прежних запусков (итог разметки, задания) — начинаем с чистого листа
    foreach ($n in 'mvmix_tag.job', 'mvmix_tag_result.txt') {
        $f = Join-Path $vlcDir $n
        if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
    }
    $wd = Join-Path $vlcDir 'mvmix_work'
    if (Test-Path -LiteralPath $wd) { Remove-Item -LiteralPath $wd -Recurse -Force }
    Copy-Item -LiteralPath (Join-Path $Here 'mvmix_tag.ps1') -Destination (Join-Path $tools 'mvmix_tag.ps1') -Force
    Copy-Item -LiteralPath (Join-Path $Here 'mvmix_remux.ps1') -Destination (Join-Path $tools 'mvmix_remux.ps1') -Force
    $ff = Join-Path $Here 'ffmpeg.exe'
    if (Test-Path -LiteralPath $ff) {
        Copy-Chunked $ff (Join-Path $tools 'ffmpeg.exe') 32 78 'ffmpeg.exe'
        Report ('Инструменты: ffmpeg.exe, mvmix_tag.ps1, mvmix_remux.ps1 -> ' + $tools)
    } else {
        Report ('ВНИМАНИЕ: ffmpeg.exe не найден рядом с установщиком — выравнивание громкости будет недоступно до копирования его в ' + $tools)
    }
    Set-Progress 82 'Проверяю настройки VLC...'
    $r = Invoke-Setup 'Install'
    foreach ($line in ($r[1] -split "`r?`n")) { if ($line.Trim()) { Report ($line.Trim()) } }
    if ($r[0] -ne 0) {
        $script:LastError = 'Не удалось проверить настройки VLC: ' + ($r[1] + ' ' + $r[2]).Trim()
        return 1
    }
    if ($exe -and $shortcut) {
        Set-Progress 90 'Создаю ярлык «MV Mix»...'
        $desk = $Desktop
        if (-not $desk) { $desk = [Environment]::GetFolderPath('Desktop') }
        New-Shortcut $exe $launcher $desk
        Report ('Ярлык: ' + (Join-Path $desk 'MV Mix.lnk') + '  (запускает VLC с автоплейлистом)')
    } elseif (-not $exe) {
        Report 'ВНИМАНИЕ: ярлык «MV Mix» не создан — VLC не найден. Установите VLC и запустите install.bat ещё раз.'
    } else {
        Report 'ВНИМАНИЕ: ярлык «MV Mix» не создан (галочка снята) — включить автоплейлист можно только с ним: запустите install.bat ещё раз.'
    }
    Set-Progress 96 'Проверяю...'
    foreach ($f in (Join-Path $intf 'mvmix.lua'), (Join-Path $ext 'mvmix_ui.lua'), (Join-Path $tools 'mvmix_tag.ps1'),
                    (Join-Path $tools 'mvmix_remux.ps1'), $launcher) {
        if (-not (Test-Path -LiteralPath $f)) { $script:LastError = 'Файл не на месте: ' + $f; return 1 }
    }
    Set-Progress 100 'Установка завершена'
    Report 'Готово. Автоплейлист запускается ярлыком «MV Mix»; обычный VLC плагин не трогает — в нём нет ни движка, ни пункта в меню.'
    if ($exe) {
        if (Test-Path -LiteralPath (Join-Path $vlcDir 'mvmix.cfg')) {
            Report 'Папка с клипами — из прежних настроек; проверить или сменить: Вид — MV Mix (в VLC, запущенном ярлыком «MV Mix»).'
        } else {
            Report 'При первом запуске ярлыка MV Mix спросит папку с клипами.'
        }
    }
    Report 'Настройки — в окне MV Mix: Вид — MV Mix (только в VLC, запущенном ярлыком). Удаление — uninstall.bat.'
    $script:VlcExeFound = $exe
    $script:Launcher = $launcher
    return 0
}

# ------------------------------------------------------------------- консольный режим
# Write-Host, а не Write-Output: сообщения шагов не должны попадать в вывод
# Invoke-Install (иначе код возврата превратится в массив)
function Set-Progress([double]$pct, [string]$step) { Write-Host ('[' + [int]$pct + '%] ' + $step) }
function Report([string]$text) { Write-Host ('       ' + $text) }
$script:VlcExeFound = $null
$script:Launcher = $null

if ($Silent) {
    $rc = Invoke-Install $true
    if ($rc -ne 0) { Write-Output ('ОШИБКА: ' + $script:LastError) }
    exit $rc
}

# ------------------------------------------------------------------- окно
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$form = New-Object System.Windows.Forms.Form
$form.Text = 'Установка MV Mix ' + $Version
$form.ClientSize = New-Object System.Drawing.Size(640, 470)
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.StartPosition = 'CenterScreen'
$font = New-Object System.Drawing.Font('Segoe UI', 9)

function Add-Control($c, [int]$x, [int]$y, [int]$w, [int]$h) { $c.SetBounds($x, $y, $w, $h); $c.Font = $font; [void]$form.Controls.Add($c); return $c }

$lTitle = Add-Control (New-Object System.Windows.Forms.Label) 16 12 608 26
$lTitle.Font = New-Object System.Drawing.Font('Segoe UI', 14, [System.Drawing.FontStyle]::Bold)
$lTitle.Text = 'MV Mix ' + $Version
$lSub = Add-Control (New-Object System.Windows.Forms.Label) 16 42 608 20
$lSub.Text = 'Автоплейлист музыкальных клипов для VLC 3.x — установка'
$lInfo = Add-Control (New-Object System.Windows.Forms.Label) 16 66 608 42
$lInfo.Text = ''
$chk = Add-Control (New-Object System.Windows.Forms.CheckBox) 16 112 608 22
$chk.Text = 'Ярлык «MV Mix» на рабочем столе (запускает VLC с автоплейлистом)'
$chk.Checked = $true
$bar = Add-Control (New-Object System.Windows.Forms.ProgressBar) 16 142 608 22
$bar.Minimum = 0; $bar.Maximum = 100
$lStep = Add-Control (New-Object System.Windows.Forms.Label) 16 172 608 20
$lStep.Text = 'Нажмите «Установить».'
$log = Add-Control (New-Object System.Windows.Forms.TextBox) 16 198 608 196
$log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
$log.Font = New-Object System.Drawing.Font('Consolas', 9)
$log.BackColor = [System.Drawing.SystemColors]::Window
$btnInstall = Add-Control (New-Object System.Windows.Forms.Button) 16 408 150 32
$btnInstall.Text = 'Установить'
$btnLaunch = Add-Control (New-Object System.Windows.Forms.Button) 180 408 150 32
$btnLaunch.Text = 'Запустить VLC'
$btnLaunch.Enabled = $false
$btnClose = Add-Control (New-Object System.Windows.Forms.Button) 474 408 150 32
$btnClose.Text = 'Закрыть'
$form.AcceptButton = $btnInstall

$script:Done = $false
$script:Result = -1
function Set-Progress([double]$pct, [string]$step) {
    $bar.Value = [int][Math]::Min(100, [Math]::Max(0, $pct))
    $lStep.Text = $step
    $form.Refresh(); [System.Windows.Forms.Application]::DoEvents()
}
function Report([string]$text) {
    $log.AppendText($text + "`r`n")
    $form.Refresh(); [System.Windows.Forms.Application]::DoEvents()
}

$exe0 = Find-Vlc
if ($exe0) { $lInfo.Text = 'VLC: ' + (Get-VlcVersion $exe0) + ' — ' + $exe0 + "`r`n" + 'Каталог установки: ' + (Join-Path $env:APPDATA 'vlc') }
else { $lInfo.Text = 'VLC не найден — установите VLC 3.x (vlc-3.0.24-win64.exe в папке MV Mix).' + "`r`n" + 'Каталог установки: ' + (Join-Path $env:APPDATA 'vlc') }

$btnInstall.Add_Click({
    $btnInstall.Enabled = $false
    $log.Clear()
    $script:Result = Invoke-Install $chk.Checked
    if ($script:Result -eq 0) {
        $lStep.Text = 'Установка завершена. Окно закроется, когда вы нажмёте «Закрыть».'
        $lStep.ForeColor = [System.Drawing.SystemColors]::WindowText
        $btnInstall.Text = 'Установлено'
        if ($script:VlcExeFound) { $btnLaunch.Enabled = $true }
    } else {
        $lStep.Text = 'Ошибка: ' + $script:LastError
        $lStep.ForeColor = [System.Drawing.Color]::Firebrick
        $log.AppendText('ОШИБКА: ' + $script:LastError + "`r`n")
        $btnInstall.Text = 'Повторить'
        $btnInstall.Enabled = $true
    }
    $script:Done = $true
})
$btnLaunch.Add_Click({ if ($script:VlcExeFound -and $script:Launcher) { Start-MvMix $script:VlcExeFound $script:Launcher } })
$btnClose.Add_Click({ $form.Close() })

if ($SelfTest) {
    # окно за пределами экрана и прозрачное: ничего не видно, но элементы работают
    $form.StartPosition = 'Manual'
    $form.Location = New-Object System.Drawing.Point(-20000, -20000)
    $form.Opacity = 0
    $form.ShowInTaskbar = $false
    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 300
    $timer.Add_Tick({
        if (-not $script:Started) {
            $script:Started = $true
            $btnInstall.PerformClick()
        } elseif ($script:Done) {
            $timer.Stop()
            $lines = @(
                ('progress=' + $bar.Value),
                ('step=' + $lStep.Text),
                ('result=' + $script:Result),
                ('install_enabled=' + $btnInstall.Enabled),
                ('install_text=' + $btnInstall.Text),
                ('launch_enabled=' + $btnLaunch.Enabled),
                ('log_lines=' + ($log.Lines | Where-Object { $_ -ne '' }).Count),
                ('form_open=' + (-not $form.IsDisposed))
            )
            [IO.File]::WriteAllLines($ReportFile, [string[]]$lines, (New-Object Text.UTF8Encoding($false)))
            $form.Close()
        }
    })
    $script:Started = $false
    $timer.Start()
}
[System.Windows.Forms.Application]::Run($form)
