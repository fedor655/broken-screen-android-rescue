# Забирает с телефона (режим «Передача фото») новые снимки экрана. Только чтение. Восстановлено из переписки.
param([string]$Out = "$PSScriptRoot\shots", [int]$Last = 1)
$ErrorActionPreference = 'Stop'
$t0 = Get-Date
$sh = New-Object -ComObject Shell.Application

function Get-Child($folder, $name) { foreach ($i in $folder.Items()) { if ($i.Name -eq $name) { return $i } } }

$dev = $null
while (-not $dev -and ((Get-Date) - $t0).TotalSeconds -lt 15) {
    foreach ($i in $sh.NameSpace(17).Items()) { if (-not $i.IsFileSystem -and $i.Path -match 'vid_2717') { $dev = $i } }
    if (-not $dev) { Start-Sleep -Milliseconds 500 }
}
if (-not $dev) { 'Windows: phone not visible'; exit 2 }

$storage = $null
while (-not $storage -and ((Get-Date) - $t0).TotalSeconds -lt 20) {
    $storage = @($dev.GetFolder.Items())[0]
    if (-not $storage) { Start-Sleep -Milliseconds 500 }
}
if (-not $storage) { 'Windows: storage closed'; exit 3 }

$dcim = Get-Child $storage.GetFolder 'DCIM'
$dir = Get-Child $dcim.GetFolder 'Screenshots'
if (-not $dir) { 'no Screenshots folder'; exit 4 }

$known = "$PSScriptRoot\known_shots.txt"
$old = @{}
if (Test-Path $known) { Get-Content $known -Encoding UTF8 | ForEach-Object { $old[$_] = $true } }
$items = @($dir.GetFolder.Items())
$names = $items | ForEach-Object { $_.Name }
$fresh = @($items | Where-Object { -not $old.ContainsKey($_.Name) } | Sort-Object { $_.Name })
"screenshots on phone: $($items.Count), new since last time: $($fresh.Count)"
$pick = @($fresh | Select-Object -Last $Last)
$dest = $sh.NameSpace($Out)
foreach ($f in $pick) {
    $dest.CopyHere($f, 1044)
    $base = [IO.Path]::GetFileNameWithoutExtension($f.Name)
    for ($k = 0; $k -lt 40; $k++) {
        $g = Get-ChildItem $Out -Filter "$base*" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($g -and $g.Length -gt 0) { Start-Sleep -Milliseconds 200; if ((Get-Item $g.FullName).Length -eq $g.Length) { break } }
        Start-Sleep -Milliseconds 150
    }
    if ($g) { "$($g.FullName)  $($g.Length) bytes" } else { "not copied: $($f.Name)" }
}
Set-Content -Path $known -Value $names -Encoding UTF8
"took $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
