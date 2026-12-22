# MV Mix — удаление с окном (v1.0.2)
# Окно не закрывается само: видно каждый шаг и журнал. Удаляются только файлы
# MV Mix и его ключи в настройках VLC (прежние значения возвращаются);
# метки громкости в клипах остаются — это обычные метаданные.
# Запуск: uninstall.bat или
#   powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1
# Параметры как у install.ps1 (-Silent, -AppData, -Desktop, -SelfTest, -ReportFile)
param(
    [switch]$Silent, [switch]$SelfTest,
    [string]$AppData = '', [string]$Desktop = '', [string]$ReportFile = ''
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}   # читаемый вывод в -Silent
$Version = '1.0.2'
$Here    = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($AppData) { $env:APPDATA = $AppData }
$script:LastError = ''

function Test-VlcRunning { return [bool](Get-Process -Name vlc -ErrorAction SilentlyContinue) }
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

function Invoke-Uninstall([bool]$removeCfg) {
    $vlcDir = Join-Path $env:APPDATA 'vlc'
    $tools = Join-Path $vlcDir 'mvmix'
    Set-Progress 3 'Проверяю...'
    if (Test-VlcRunning) {
        $script:LastError = 'VLC запущен. Закройте его и нажмите «Удалить» ещё раз (VLC перезаписывает свои настройки при выходе).'
        return 1
    }
    Set-Progress 10 'Удаляю файлы плагина...'
    # в папках самого VLC оставались файлы прежних версий
    foreach ($f in (Join-Path $vlcDir 'lua\intf\mvmix.lua'), (Join-Path $vlcDir 'lua\extensions\mvmix_ui.lua'),
                    (Join-Path $vlcDir 'lua\extensions\mvmix_playlist.lua')) {
        if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force; Report ('удалён ' + $f) }
    }
    # ссылки на каталог данных MV Mix в общих папках Windows: их создаёт
    # сценарий запуска, когда в имени папки пользователя есть нелатинские буквы
    foreach ($root in @($env:PUBLIC, $env:ProgramData)) {
        if (-not $root) { continue }
        foreach ($d in @(Get-ChildItem -LiteralPath $root -Directory -Filter 'MV-Mix-data-*' -ErrorAction SilentlyContinue)) {
            $t = @($d.Target) -join ''
            if ($t -and $t.StartsWith($tools, [StringComparison]::OrdinalIgnoreCase)) {
                [IO.Directory]::Delete($d.FullName); Report ('удалена ссылка ' + $d.FullName)
            }
        }
    }
    Set-Progress 25 'Удаляю служебные файлы...'
    foreach ($n in 'mvmix.reload', 'mvmix_tag.job', 'mvmix_tag_result.txt', 'mvmix.log', 'mvmix_first.ps1', 'mvmix_first.vbs',
                   'mvmix_first.answer', 'mvmix_first_kill.ps1', 'mvmix_first_kill.vbs') {
        $f = Join-Path $vlcDir $n
        if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
    }
    foreach ($d in (Join-Path $vlcDir 'mvmix_work'), $tools) {
        if (Test-Path -LiteralPath $d) { Remove-Item -LiteralPath $d -Recurse -Force; Report ('удалён ' + $d) }
    }
    if ($removeCfg) {
        $f = Join-Path $vlcDir 'mvmix.cfg'
        if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force; Report 'удалён mvmix.cfg (настройки MV Mix)' }
    }
    Set-Progress 50 'Удаляю ярлык...'
    $desk = $Desktop
    if (-not $desk) { $desk = [Environment]::GetFolderPath('Desktop') }
    $lnk = Join-Path $desk 'MV Mix.lnk'
    if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Report ('удалён ' + $lnk) }
    Set-Progress 65 'Возвращаю настройки VLC...'
    if (Test-Path -LiteralPath (Join-Path $Here 'mvmix_setup.ps1')) {
        $r = Invoke-Setup 'Uninstall'
        foreach ($line in ($r[1] -split "`r?`n")) { if ($line.Trim()) { Report ($line.Trim()) } }
        if ($r[0] -ne 0) { $script:LastError = 'Не удалось вернуть настройки VLC: ' + ($r[1] + ' ' + $r[2]).Trim(); return 1 }
    } else {
        Report 'mvmix_setup.ps1 не найден рядом — настройки VLC не менялись. Если VLC при обычном запуске сам открывает плейлист MV Mix, уберите «luaintf» и «mvmix»: Инструменты — Настройки — Все — Интерфейсы.'
    }
    Set-Progress 100 'Удаление завершено'
    Report ('Готово. Настройки MV Mix' + $(if ($removeCfg) { ' удалены.' } else { ' (mvmix.cfg) сохранены — при следующей установке папка будет та же.' }))
    Report 'Метки громкости в файлах клипов остались: это обычные метаданные, они не мешают воспроизведению.'
    return 0
}

function Set-Progress([double]$pct, [string]$step) { Write-Host ('[' + [int]$pct + '%] ' + $step) }
function Report([string]$text) { Write-Host ('       ' + $text) }

if ($Silent) {
    $rc = Invoke-Uninstall $false
    if ($rc -ne 0) { Write-Output ('ОШИБКА: ' + $script:LastError) }
    exit $rc
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = New-Object System.Windows.Forms.Form
$form.Text = 'Удаление MV Mix ' + $Version
$form.ClientSize = New-Object System.Drawing.Size(640, 400)
$form.FormBorderStyle = 'FixedDialog'; $form.MaximizeBox = $false; $form.MinimizeBox = $false
$form.StartPosition = 'CenterScreen'
$font = New-Object System.Drawing.Font('Segoe UI', 9)
function Add-Control($c, [int]$x, [int]$y, [int]$w, [int]$h) { $c.SetBounds($x, $y, $w, $h); $c.Font = $font; [void]$form.Controls.Add($c); return $c }

$lTitle = Add-Control (New-Object System.Windows.Forms.Label) 16 12 608 26
$lTitle.Font = New-Object System.Drawing.Font('Segoe UI', 14, [System.Drawing.FontStyle]::Bold)
$lTitle.Text = 'Удаление MV Mix ' + $Version
$lSub = Add-Control (New-Object System.Windows.Forms.Label) 16 42 608 40
$lSub.Text = 'Будут удалены файлы плагина и его строки в настройках VLC (прежние значения вернутся).' + "`r`n" + 'Метки громкости в файлах клипов остаются — они не мешают воспроизведению.'
$chk = Add-Control (New-Object System.Windows.Forms.CheckBox) 16 88 608 22
$chk.Text = 'Удалить также настройки MV Mix (папка с клипами)'
$bar = Add-Control (New-Object System.Windows.Forms.ProgressBar) 16 116 608 22
$bar.Minimum = 0; $bar.Maximum = 100
$lStep = Add-Control (New-Object System.Windows.Forms.Label) 16 146 608 20
$lStep.Text = 'Нажмите «Удалить».'
$log = Add-Control (New-Object System.Windows.Forms.TextBox) 16 172 608 180
$log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
$log.Font = New-Object System.Drawing.Font('Consolas', 9)
$log.BackColor = [System.Drawing.SystemColors]::Window
$btnGo = Add-Control (New-Object System.Windows.Forms.Button) 16 364 150 32
$btnGo.Text = 'Удалить'
$btnClose = Add-Control (New-Object System.Windows.Forms.Button) 474 364 150 32
$btnClose.Text = 'Закрыть'
$form.AcceptButton = $btnGo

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
$btnGo.Add_Click({
    $btnGo.Enabled = $false
    $log.Clear()
    $script:Result = Invoke-Uninstall $chk.Checked
    if ($script:Result -eq 0) {
        $lStep.Text = 'Удаление завершено. Окно закроется, когда вы нажмёте «Закрыть».'
        $btnGo.Text = 'Удалено'
    } else {
        $lStep.Text = 'Ошибка: ' + $script:LastError
        $lStep.ForeColor = [System.Drawing.Color]::Firebrick
        $log.AppendText('ОШИБКА: ' + $script:LastError + "`r`n")
        $btnGo.Text = 'Повторить'
        $btnGo.Enabled = $true
    }
    $script:Done = $true
})
$btnClose.Add_Click({ $form.Close() })

if ($SelfTest) {
    $form.StartPosition = 'Manual'
    $form.Location = New-Object System.Drawing.Point(-20000, -20000)
    $form.Opacity = 0
    $form.ShowInTaskbar = $false
    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 300
    $timer.Add_Tick({
        if (-not $script:Started) { $script:Started = $true; $btnGo.PerformClick() }
        elseif ($script:Done) {
            $timer.Stop()
            $lines = @(('progress=' + $bar.Value), ('step=' + $lStep.Text), ('result=' + $script:Result),
                       ('go_enabled=' + $btnGo.Enabled), ('go_text=' + $btnGo.Text),
                       ('log_lines=' + ($log.Lines | Where-Object { $_ -ne '' }).Count))
            [IO.File]::WriteAllLines($ReportFile, [string[]]$lines, (New-Object Text.UTF8Encoding($false)))
            $form.Close()
        }
    })
    $script:Started = $false
    $timer.Start()
}
[System.Windows.Forms.Application]::Run($form)
