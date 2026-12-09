# Pomiar zuzycia zasobow kontenerow narzedzia (CPU, RAM) + rozmiar obrazow i wolumenow.
# Wersja dla Windows (wywolywana przez measure.bat), odpowiednik measure.sh.
#
#   scripts\measure.bat [czas_s=300] [co_ile_s=5] [etykieta=pomiar]
param(
    [int]$Duration = 300,
    [int]$Interval = 5,
    [string]$Label = "pomiar"
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$Project = "jemiola-labeler"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Csv = "measurements\${Stamp}_${Label}.csv"
$Txt = "measurements\${Stamp}_${Label}.txt"

$containers = @(docker ps --filter "label=com.docker.compose.project=$Project" --format '{{.Names}}')
if ($containers.Count -eq 0) {
    Write-Error "Zadne kontenery projektu $Project nie dzialaja - uruchom scripts\start.bat"
}

function To-MiB([string]$s) {
    if ($s -notmatch '^([0-9.]+)\s*([A-Za-z]+)$') { return 0 }
    $n = [double]::Parse($Matches[1], [Globalization.CultureInfo]::InvariantCulture)
    switch -CaseSensitive ($Matches[2]) {
        "B" { return $n / 1048576 }
        { $_ -in "KiB", "kB" } { return $n / 1024 }
        { $_ -in "MiB", "MB" } { return $n }
        { $_ -in "GiB", "GB" } { return $n * 1024 }
        default { return $n }
    }
}

$inv = [Globalization.CultureInfo]::InvariantCulture
"timestamp,container,cpu_percent,mem_mib,pids" | Set-Content -Encoding utf8 $Csv
Write-Host "Pomiar ${Duration}s co ${Interval}s: $($containers -join ' ') -> $Csv"

$rows = New-Object System.Collections.Generic.List[object]
$end = (Get-Date).AddSeconds($Duration)
while ((Get-Date) -lt $end) {
    $ts = Get-Date -Format "yyyy-MM-ddTHH:mm:ssK"
    $lines = docker stats --no-stream --format '{{.Name}};{{.CPUPerc}};{{.MemUsage}};{{.PIDs}}' @containers
    foreach ($line in $lines) {
        $p = $line -split ';'
        $cpu = [double]::Parse(($p[1] -replace '%', ''), $inv)
        $mem = To-MiB (($p[2] -split ' / ')[0].Trim())
        $row = [pscustomobject]@{ ts = $ts; name = $p[0]; cpu = $cpu; mem = $mem; pids = $p[3] }
        $rows.Add($row)
        ("{0},{1},{2},{3},{4}" -f $ts, $p[0], $cpu.ToString($inv), $mem.ToString("0.0", $inv), $p[3]) |
            Add-Content -Encoding utf8 $Csv
    }
    Start-Sleep -Seconds $Interval
}

$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
$out = New-Object System.Collections.Generic.List[string]
$out.Add("Pomiar: $Label, $(Get-Date -Format s), ${Duration}s co ${Interval}s")
$out.Add("Host: Windows $([Environment]::OSVersion.Version), CPU: $([Environment]::ProcessorCount), RAM: $ram GiB (Docker Desktop/WSL ma wlasny limit)")
$out.Add("")
$out.Add("Kontener                         CPU% sr   CPU% max   RAM MiB sr   RAM MiB max")
foreach ($g in ($rows | Group-Object name)) {
    $c = $g.Group | Measure-Object cpu -Average -Maximum
    $m = $g.Group | Measure-Object mem -Average -Maximum
    $out.Add(("{0,-32} {1,8:N2} {2,10:N2} {3,12:N1} {4,13:N1}" -f $g.Name, $c.Average, $c.Maximum, $m.Average, $m.Maximum))
}
$peak = ($rows | Group-Object ts | ForEach-Object { ($_.Group | Measure-Object mem -Sum).Sum } | Measure-Object -Maximum).Maximum
$out.Add("")
$out.Add(("RAM razem (najwyzsza probka): {0:N1} MiB" -f $peak))
$out.Add("")
$out.Add("Obrazy:")
foreach ($c in $containers) {
    $img = docker inspect --format '{{.Config.Image}}' $c
    $size = [double](docker image inspect --format '{{.Size}}' $img)
    $out.Add(("  {0,-40} {1:N0} MiB" -f $img, ($size / 1MB)))
}
$out.Add("Wolumeny:")
foreach ($v in (docker volume ls -q --filter "label=com.docker.compose.project=$Project")) {
    $du = (docker run --rm -v "${v}:/v:ro" postgres:16-alpine du -sh /v) -split "`t"
    $out.Add(("  {0,-40} {1}" -f $v, $du[0]))
}
$out | Tee-Object -FilePath $Txt
