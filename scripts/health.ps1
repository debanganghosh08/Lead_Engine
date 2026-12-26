# Health loop: one line every 2 minutes to logs\health.log, folder size every 10 minutes. PID in logs\health.pid
$root = Split-Path $PSScriptRoot -Parent
$PID | Out-File "$root\logs\health.pid" -Encoding ascii
$i = 0
while ($true) {
  $d=Get-PSDrive C; $p=Get-CimInstance Win32_PageFileUsage; $o=Get-CimInstance Win32_OperatingSystem
  $line = "{0} freeC={1:N1}GB pagefile={2:N1}GB used={3:N1}GB freeRAM={4:N1}GB" -f (Get-Date -Format s),($d.Free/1GB),(($p|Measure-Object AllocatedBaseSize -Sum).Sum/1024),(($p|Measure-Object CurrentUsage -Sum).Sum/1024),($o.FreePhysicalMemory/1MB)
  if ($i % 5 -eq 0) {
    $s = (Get-ChildItem $root -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    $line += " lead_engine={0:N2}GB" -f ($s/1GB)
  }
  Add-Content "$root\logs\health.log" $line -Encoding utf8
  $i++; Start-Sleep -Seconds 120
}
