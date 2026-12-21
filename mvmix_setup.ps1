# MV Mix - VLC settings (vlcrc) helper for install.ps1 / uninstall.ps1.
# ASCII-only on purpose (Windows PowerShell 5.1 reads ANSI scripts unless
# they carry a BOM).
#
# The installer does NOT write anything into vlcrc: the playlist is started
# by the "MV Mix" shortcut (vlc.exe --extraintf "luaintf{intf=mvmix}") and
# the session settings are applied by the engine itself, so a plain VLC is
# left untouched.
#
# Both modes only take back what EARLIER versions of the installer left in
# vlcrc, keeping every other VLC setting as is - also when a newer VLC 3.x
# has rewritten vlcrc in its own layout:
#   * "extraintf" / "lua-intf": our entry is removed; the user's own
#     interfaces and Lua scripts are kept;
#   * the other keys are restored to their pre-install lines (backup
#     vlcrc.mvmix-orig: a byte-exact copy saved by the old installer);
#   * a file without our block and without our interface entries is not
#     touched at all, nor is a file where there is nothing to remove;
#   * the file is handled byte for byte (Latin-1 round trip): encoding of
#     paths, the BOM and line endings survive untouched.
#   powershell -NoProfile -ExecutionPolicy Bypass -File mvmix_setup.ps1 -Mode Install
#   powershell -NoProfile -ExecutionPolicy Bypass -File mvmix_setup.ps1 -Mode Uninstall
param(
    [ValidateSet('Install', 'Uninstall')][string]$Mode = 'Install'
)
$ErrorActionPreference = 'Stop'

$vlcDir = Join-Path $env:APPDATA 'vlc'
$vlcrc  = Join-Path $vlcDir 'vlcrc'
$backup = Join-Path $vlcDir 'vlcrc.mvmix-orig'

$LUA_OURS_SIMPLE = 'luaintf'
$beginMark = '# --- MV Mix begin ---'
$endMark   = '# --- MV Mix end ---'

# keys the OLD installer wrote; all of them are applied by the engine now
$plain = [ordered]@{
    'video-title-show'                  = '0'
    'qt-video-autoresize'               = '0'
    'qt-continue'                       = '0'
    'audio-replay-gain-mode'            = 'album'
    'audio-replay-gain-default'         = '-5'
    'audio-replay-gain-preamp'          = '0'
    'audio-replay-gain-peak-protection' = '1'
}
$allKeys = @('extraintf', 'lua-intf') + @($plain.Keys)

# Latin-1 maps every byte to a character and back: whatever encoding VLC or
# the user used for paths, the text round-trips unchanged.
$latin1 = [Text.Encoding]::GetEncoding(28591)

# Bytes <-> text directly: File.ReadAllText would honour a UTF-8 BOM and
# decode as UTF-8 regardless of the encoding passed, so bytes go through
# GetString/GetBytes instead - the BOM just stays in front of line one.
function Read-Text([string]$path) {
    return $latin1.GetString([IO.File]::ReadAllBytes($path))
}
function Get-Newline([string]$text) {
    if ($text.Contains("`r`n")) { return "`r`n" }
    return "`n"
}
# Lines of a text; a final newline shows as a trailing '' element
function Get-Lines([string]$text) {
    return @($text -split "\r?\n")
}
function Save-Vlcrc([string[]]$lines, [string]$newline) {
    [IO.File]::WriteAllBytes($vlcrc, $latin1.GetBytes(($lines -join $newline)))
}

function Key-Pattern([string]$key, [bool]$withComment) {
    # a settings line: optional leading spaces, optional '#', key, '='
    $c = ''
    if ($withComment) { $c = '#?' }
    return ('^\s*' + $c + [regex]::Escape($key) + '\s*=')
}

# value of the first ACTIVE (uncommented) line of the key, or $null
function Get-Setting([string[]]$lines, [string]$key) {
    $pat = Key-Pattern $key $false
    foreach ($ln in $lines) {
        if ($ln -match $pat) { return ($ln -replace $pat, '').Trim() }
    }
    return $null
}

# VLC separates interface entries with ':' (',' also occurs in old files)
function Split-Intf([string]$value) {
    if (-not $value) { return @() }
    return @($value -split '[:,]' | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
}
function Test-OurParam([string]$entry) {
    return ($entry -match '^luaintf\{\s*intf\s*=\s*mvmix\s*\}$')
}
# Is "lua-intf" set to a script other than ours?
function Test-ForeignLua([string]$luaCur) {
    return [bool]($luaCur -and $luaCur -ne 'mvmix')
}

# lines without the MV Mix block and without any of the MV Mix keys
function Remove-Mvmix([string[]]$lines) {
    $out = New-Object System.Collections.Generic.List[string]
    $inBlock = $false
    foreach ($ln in $lines) {
        if ($ln -eq $beginMark) { $inBlock = $true; continue }
        if ($ln -eq $endMark)   { $inBlock = $false; continue }
        if ($inBlock) { continue }
        $drop = $false
        foreach ($k in $allKeys) {
            if ($ln -match (Key-Pattern $k $false)) { $drop = $true; break }
        }
        if (-not $drop) { $out.Add($ln) }
    }
    return $out.ToArray()
}

try {
    if (-not (Test-Path -LiteralPath $vlcrc)) {
        Write-Output 'vlcrc not found - nothing to do'
    } else {
        $text    = Read-Text $vlcrc
        $newline = Get-Newline $text
        $lines   = Get-Lines $text
        # does the file end with a newline? (the last element is then '')
        $finalNl = ($lines.Length -gt 0 -and $lines[$lines.Length - 1] -eq '')
        if ($finalNl) {
            if ($lines.Length -eq 1) { $lines = @() }
            else { $lines = @($lines[0..($lines.Length - 2)]) }
        }

        # Is it our old block at all? Without the marker and without our
        # interface entries the file is not ours to touch: the user's own
        # values of the same keys stay as they are
        $luaCur = Get-Setting $lines 'lua-intf'
        $ours   = @(Split-Intf (Get-Setting $lines 'extraintf') | Where-Object { Test-OurParam $_ })
        if (($lines -notcontains $beginMark) -and $ours.Count -eq 0 -and $luaCur -ne 'mvmix') {
            Write-Output 'vlcrc: no MV Mix settings found - file not touched'
        } else {
            $rest = Remove-Mvmix $lines

            # pre-install state saved by the old installer: restore from it
            $orig = @()
            if (Test-Path -LiteralPath $backup) {
                $orig = Get-Lines (Read-Text $backup)
            }
            $out = New-Object System.Collections.Generic.List[string]
            foreach ($ln in $rest) { $out.Add($ln) }

            # interfaces: drop our entries, keep the user's own (the plain
            # "luaintf" is theirs when it loads another Lua script)
            $keep = @(Split-Intf (Get-Setting $lines 'extraintf') | Where-Object { -not (Test-OurParam $_) })
            if (-not (Test-ForeignLua (Get-Setting $lines 'lua-intf'))) {
                $keep = @($keep | Where-Object { $_ -ne $LUA_OURS_SIMPLE })
            }
            if ($keep.Count -gt 0) { $out.Add('extraintf=' + ($keep -join ':')) }

            # Lua script: ours goes away. Only an ACTIVE pre-install line is
            # worth restoring: the commented default (#key=...) is still in the
            # file itself, VLC always writes it.
            if (Test-ForeignLua $luaCur) {
                $out.Add('lua-intf=' + $luaCur)
            } elseif ($orig.Count -gt 0) {
                foreach ($ol in $orig) {
                    if ($ol -match (Key-Pattern 'lua-intf' $false)) { $out.Add($ol); break }
                }
            }

            # the rest: the user's active pre-install values if there were any,
            # otherwise nothing (VLC defaults)
            if ($orig.Count -gt 0) {
                foreach ($k in $plain.Keys) {
                    foreach ($ol in $orig) {
                        if ($ol -match (Key-Pattern $k $false)) { $out.Add($ol); break }
                    }
                }
            }
            if ($finalNl -and $out.Count -gt 0) { $out.Add('') }

            # write only when something really changed
            $new = $out.ToArray()
            $changed = ($new.Length -ne $lines.Length)
            if (-not $changed) {
                for ($i = 0; $i -lt $lines.Length; $i++) {
                    if ([string]$new[$i] -cne [string]$lines[$i]) { $changed = $true; break }
                }
            }
            if ($changed) {
                Save-Vlcrc $new $newline
                Write-Output 'vlcrc: MV Mix autostart removed, previous values restored'
            } else {
                Write-Output 'vlcrc: nothing of MV Mix to remove - file not touched'
            }
        }
    }
    if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Force }
    exit 0
} catch {
    Write-Output ('ERROR: ' + $_.Exception.Message)
    exit 1
}
