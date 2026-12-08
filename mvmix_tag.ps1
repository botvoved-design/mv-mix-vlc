# MV Mix - loudness tagging worker (v1.0.2)
# Measures clips with ffmpeg (up to 4 at a time) and shows a progress
# window. Launched detached by the engine (mvmix.lua, run_detached) when a
# playlist is being (re)built and some clips have no loudness metadata; the
# engine waits for the worker, then builds the playlist.
# Talks to the engine through files only:
#   MVMIX_ARG            work directory relative to %APPDATA%\vlc (ASCII)
#   <work>\mN.txt        job: UTF-8 (BOM) file with the clip path
#   <work>\mN.run        created by the worker when ffmpeg starts
#   <work>\mN.err        ffmpeg stderr with the loudnorm JSON  [worker]
#   <work>\mN.done       ffmpeg exit code ("0" = ok)           [worker]
#   <work>\progress.txt  "done TAB total TAB failed TAB current" (engine)
#   <work>\cancel.txt    created when the user presses the button
#   <work>\finished.txt  created by the engine: close and exit
# The worker also exits by itself when there is nothing to do for 30
# seconds (e.g. VLC was closed in the middle of tagging).
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$vlcDir = Join-Path $env:APPDATA 'vlc'
$work = Join-Path $vlcDir 'mvmix_work'
if ($env:MVMIX_ARG) { $work = Join-Path $vlcDir $env:MVMIX_ARG }
$ffmpeg = Join-Path $vlcDir 'mvmix\ffmpeg.exe'
$prog = Join-Path $work 'progress.txt'
$cancelf = Join-Path $work 'cancel.txt'
$finf = Join-Path $work 'finished.txt'
$utf8 = New-Object Text.UTF8Encoding($false)
$MAXP = 4

if (-not (Test-Path -LiteralPath $ffmpeg)) { exit 2 }
if (-not (Test-Path -LiteralPath $work)) { exit 3 }

# ---------------- progress window ----------------
$script:closed = $false
$l1 = $null; $l2 = $null; $bar = $null; $form = $null
try {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()

    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'MV Mix - подготовка плейлиста'
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    $form.ClientSize = New-Object System.Drawing.Size(520, 150)

    $l1 = New-Object System.Windows.Forms.Label
    $l1.SetBounds(14, 12, 492, 20)
    $l1.Text = 'Подготовка...'
    $bar = New-Object System.Windows.Forms.ProgressBar
    $bar.SetBounds(14, 40, 492, 20)
    $l2 = New-Object System.Windows.Forms.Label
    $l2.SetBounds(14, 68, 492, 44)
    $l2.AutoEllipsis = $true
    $b = New-Object System.Windows.Forms.Button
    $b.Text = 'Остановить'
    $b.SetBounds(420, 112, 86, 28)
    $b.Add_Click({ [IO.File]::WriteAllText($cancelf, '1') })
    $note = New-Object System.Windows.Forms.Label
    $note.SetBounds(14, 116, 396, 20)
    $note.Text = 'Измеряется громкость новых клипов. Окно можно закрыть - разметка продолжится.'
    [void]$form.Controls.AddRange(@($l1, $bar, $l2, $b, $note))
    $form.Add_FormClosed({ $script:closed = $true })

    # поверх остальных окон только первые секунды, чтобы окно заметили
    $form.TopMost = $true
    $tm = New-Object System.Windows.Forms.Timer
    $tm.Interval = 2500
    $tm.Add_Tick({ $form.TopMost = $false; $tm.Stop() })
    $tm.Start()
    [void]$form.Show()
    $form.Activate()
} catch {
    $script:closed = $true        # нет графического сеанса: работаем без окна
}

function Get-JobIds {
    $set = @{}
    foreach ($fi in (Get-ChildItem -LiteralPath $work -Filter 'm*.txt' -File)) {
        if ($fi.BaseName -match '^m\d+$') { $set[$fi.BaseName] = $true }
    }
    return $set
}

$running = @{}
$idleSince = Get-Date

while ($true) {
    # 1. collect finished measurements
    foreach ($id in @($running.Keys)) {
        $r = $running[$id]
        if ($r.proc.HasExited) {
            $text = ''
            try { $text = $r.task.Result } catch {}
            [IO.File]::WriteAllText((Join-Path $work ($id + '.err')), $text, $utf8)
            [IO.File]::WriteAllText((Join-Path $work ($id + '.done')), [string]$r.proc.ExitCode)
            try { $r.proc.Dispose() } catch {}
            $running.Remove($id)
        }
    }

    # 2. start new measurements (up to $MAXP at a time)
    $jobs = Get-JobIds
    foreach ($id in @($jobs.Keys | Sort-Object)) {
        if ($running.Count -ge $MAXP) { break }
        if ($running.ContainsKey($id)) { continue }
        $donef = Join-Path $work ($id + '.done')
        if (Test-Path -LiteralPath $donef) { continue }
        $path = [IO.File]::ReadAllText((Join-Path $work ($id + '.txt'))).Trim([char]0xFEFF).Trim()
        if ($path.Length -lt 4) { continue }        # job file is still being written
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $ffmpeg
        $psi.Arguments = '-hide_banner -nostats -nostdin -vn -sn -dn -map 0:a:0 ' +
            '-af loudnorm=print_format=json -f null - -i "' + $path + '"'
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $psi.RedirectStandardError = $true
        $psi.RedirectStandardOutput = $true
        $p = New-Object System.Diagnostics.Process
        $p.StartInfo = $psi
        try { [void]$p.Start() } catch {
            [IO.File]::WriteAllText((Join-Path $work ($id + '.err')), '', $utf8)
            [IO.File]::WriteAllText($donef, '998')
            continue
        }
        [IO.File]::WriteAllText((Join-Path $work ($id + '.run')), '1')
        try { $p.PriorityClass = 'BelowNormal' } catch {}
        $running[$id] = @{
            proc = $p
            task = $p.StandardError.ReadToEndAsync()
            sink = $p.StandardOutput.ReadToEndAsync()
        }
    }

    # 3. progress window
    if (-not $script:closed) {
        if (Test-Path -LiteralPath $prog) {
            try {
                $t = [IO.File]::ReadAllText($prog) -split "`t"
                if ($t.Count -ge 4) {
                    $d = 0; $n = 0; $fl = 0
                    [int32]::TryParse($t[0], [ref]$d) | Out-Null
                    [int32]::TryParse($t[1], [ref]$n) | Out-Null
                    [int32]::TryParse($t[2], [ref]$fl) | Out-Null
                    $l1.Text = "Размечено $d из $n   (ошибок: $fl)"
                    if ($n -gt 0) {
                        $bar.Maximum = $n
                        $bar.Value = [Math]::Min($d, $n)
                    }
                    $l2.Text = [string]$t[3]
                }
            } catch {}
        }
        [System.Windows.Forms.Application]::DoEvents()
    }

    # 4. exit conditions. The engine refreshes progress.txt every ~240 ms
    #    while tagging, so its absence or age tells that the engine is gone.
    if (Test-Path -LiteralPath $finf) { break }
    $pending = 0
    foreach ($id in $jobs.Keys) {
        if (-not $running.ContainsKey($id) -and
            -not (Test-Path -LiteralPath (Join-Path $work ($id + '.done')))) { $pending++ }
    }
    if ($running.Count -eq 0 -and $pending -eq 0) {
        $leave = $false
        if (-not (Test-Path -LiteralPath $prog)) {
            $leave = $true
        } else {
            try {
                $age = ((Get-Date) - (Get-Item -LiteralPath $prog).LastWriteTime).TotalSeconds
                if ($age -gt 90) { $leave = $true }
            } catch { $leave = $true }
        }
        if ($leave) { break }
        if (((Get-Date) - $idleSince).TotalSeconds -gt 30) { break }
    } else {
        $idleSince = Get-Date
    }
    Start-Sleep -Milliseconds 120
}

foreach ($id in @($running.Keys)) {
    try { $running[$id].proc.Kill() } catch {}
}
try { if ($form) { $form.Close() } } catch {}
