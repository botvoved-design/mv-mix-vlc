# MV Mix - VLC settings (vlcrc) helper for install.ps1 / uninstall.ps1.
# ASCII-only on purpose (Windows PowerShell 5.1 reads ANSI scripts unless
# they carry a BOM).
#
# Adds or removes ONLY what MV Mix needs, keeping every other VLC setting
# as is - also when a newer VLC 3.x has rewritten vlcrc in its own layout.
#   * "extraintf" / "lua-intf": if the user already has other interfaces or
#     another Lua script, ours is ADDED next to them (parameterised entry
#     luaintf{intf=mvmix}), and uninstall takes back only our entry;
#   * the other keys are restored on uninstall to their pre-install lines
#     (backup vlcrc.mvmix-orig: a byte-exact copy saved at the first install);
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
$LUA_OURS_PARAM  = 'luaintf{intf=mvmix}'
$beginMark = '# --- MV Mix begin ---'
$endMark   = '# --- MV Mix end ---'

# keys MV Mix needs in VLC; extraintf / lua-intf values are computed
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
# the user used for paths, the text round-trips unchanged. All lines MV Mix
# adds are plain ASCII.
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
        if ($Mode -eq 'Install') {
            # VLC has not saved its config yet: create a minimal one
            $body = @($beginMark, ('extraintf=' + $LUA_OURS_SIMPLE), 'lua-intf=mvmix')
            foreach ($k in $plain.Keys) { $body += ($k + '=' + $plain[$k]) }
            $body += $endMark
            $body += ''
            Save-Vlcrc $body "`n"
            Write-Output 'vlcrc created with MV Mix keys'
        } else {
            Write-Output 'vlcrc not found - nothing to do'
        }
        exit 0
    }

    $text   = Read-Text $vlcrc
    $newline = Get-Newline $text
    $lines  = Get-Lines $text
    # does the file end with a newline? (the last element is then '')
    $finalNl = ($lines.Length -gt 0 -and $lines[$lines.Length - 1] -eq '')
    if ($finalNl) {
        if ($lines.Length -eq 1) { $lines = @() }
        else { $lines = @($lines[0..($lines.Length - 2)]) }
    }
    $rest = Remove-Mvmix $lines

    if ($Mode -eq 'Install') {
        # keep the pre-install state once, byte for byte: uninstall restores from it
        if (-not (Test-Path -LiteralPath $backup)) {
            [IO.File]::WriteAllBytes($backup, [IO.File]::ReadAllBytes($vlcrc))
            Write-Output 'backup saved: vlcrc.mvmix-orig'
        }
        $luaCur = Get-Setting $lines 'lua-intf'
        $others = @(Split-Intf (Get-Setting $lines 'extraintf') | Where-Object { -not (Test-OurParam $_) })
        if (Test-ForeignLua $luaCur) {
            # another Lua script is configured: the plain "luaintf" entry
            # loads THAT script, so it stays; ours is added as a
            # parameterised interface entry and "lua-intf" is left alone
            $ours   = $LUA_OURS_PARAM
            $luaVal = $luaCur
        } else {
            $others = @($others | Where-Object { $_ -ne $LUA_OURS_SIMPLE })
            $ours   = $LUA_OURS_SIMPLE
            $luaVal = 'mvmix'
        }
        $out = New-Object System.Collections.Generic.List[string]
        foreach ($ln in $rest) { $out.Add($ln) }
        $out.Add($beginMark)
        $out.Add('extraintf=' + ((@($others) + $ours) -join ':'))
        $out.Add('lua-intf=' + $luaVal)
        foreach ($k in $plain.Keys) { $out.Add($k + '=' + $plain[$k]) }
        $out.Add($endMark)
        $out.Add('')                    # the file ends with a newline
        Save-Vlcrc $out.ToArray() $newline
        Write-Output ('vlcrc: ' + $allKeys.Count + ' MV Mix keys set')
    } else {
        # Uninstall: take back only our additions, leave all other settings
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
        $luaCur = Get-Setting $lines 'lua-intf'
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
        Save-Vlcrc $out.ToArray() $newline
        if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Force }
        Write-Output 'vlcrc: MV Mix keys removed, previous values restored'
    }
    exit 0
} catch {
    Write-Output ('ERROR: ' + $_.Exception.Message)
    exit 1
}
