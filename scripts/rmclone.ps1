# Deletes ONE clone made by this project. Usage: rmclone.ps1 -Name <folder name>
param([Parameter(Mandatory)][string]$Name)
$root = Split-Path $PSScriptRoot -Parent
$base = [IO.Path]::GetFullPath("$root\_vendor_tmp") + '\'
if ($Name -notmatch '^[A-Za-z0-9._-]+$' -or $Name -match '^\.+$') { throw "bad name" }
$full = [IO.Path]::GetFullPath("$base$Name")
if (-not $full.StartsWith($base, 'OrdinalIgnoreCase') -or $full -notmatch '\\lead_engine\\_vendor_tmp\\[^\\]+$') { throw "outside _vendor_tmp: $full" }
if (-not (Select-String -Path "$base\CLONES.log" -SimpleMatch "|$Name|" -Quiet)) { throw "$Name is not in CLONES.log" }
if (-not (Test-Path -LiteralPath $full)) { "already gone: $full"; exit 0 }
if ((Get-Item -LiteralPath $full -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "is a link, not a clone" }
Remove-Item -LiteralPath "\\?\$full" -Recurse -Force -Confirm:$false
Add-Content "$base\CLONES.log" "$(Get-Date -Format s)|$Name|deleted||"
"deleted $full"
