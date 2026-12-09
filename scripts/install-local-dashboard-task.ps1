param([string]$BuildDirectory='.next-nfp-production-auto-refresh',[switch]$NoStart)
$ErrorActionPreference = "Stop"
$taskName = "MacroEconomyLocalDashboard"
$runner = (Resolve-Path (Join-Path $PSScriptRoot "run-local-dashboard.ps1")).Path
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$reportDirectory = Join-Path $projectRoot 'data/reports/nfp-local'
New-Item -ItemType Directory -Path $reportDirectory -Force | Out-Null
$buildPath = [IO.Path]::GetFullPath((Join-Path $projectRoot $BuildDirectory))
if (-not $buildPath.StartsWith($projectRoot + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw 'Build must stay inside this project' }
if (-not (Test-Path -LiteralPath (Join-Path $buildPath 'BUILD_ID'))) { throw 'Configured production build is missing' }
@{nodePath=(Get-Command node.exe -ErrorAction Stop).Source;buildDirectory=$BuildDirectory} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $reportDirectory 'startup-config.json')
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
 Export-ScheduledTask -TaskName $taskName | Set-Content -LiteralPath (Join-Path $reportDirectory ('startup-task-before-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ') + '.xml'))
}
$powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$argument = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`""
$action = New-ScheduledTaskAction -Execute $powershell -Argument $argument -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartInterval (New-TimeSpan -Minutes 1) -RestartCount 999 -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
  -Settings $settings -Description "Start the production macro dashboard, release/calendar workers and automatic NFP forecast updates at Windows sign-in." -Force | Out-Null
if (-not $NoStart) { Start-ScheduledTask -TaskName $taskName }
Write-Output "Installed $taskName for $identity; starts automatically at Windows sign-in."
