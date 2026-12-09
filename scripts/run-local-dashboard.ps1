param([switch]$ValidateOnly)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$reportPath = Join-Path $projectRoot 'data/reports/nfp-local'
$config = Get-Content -LiteralPath (Join-Path $reportPath 'startup-config.json') -Raw | ConvertFrom-Json
$nodePath = [string]$config.nodePath
if (-not (Test-Path -LiteralPath $nodePath -PathType Leaf)) { throw 'Configured Node executable is missing' }
$buildPath = [IO.Path]::GetFullPath((Join-Path $projectRoot ([string]$config.buildDirectory)))
if (-not $buildPath.StartsWith($projectRoot + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw 'Build must be inside this project' }
if (-not (Test-Path -LiteralPath (Join-Path $buildPath 'BUILD_ID') -PathType Leaf)) { throw 'Build the configured production dashboard first' }
$tsxPath = Join-Path $projectRoot 'node_modules/tsx/dist/cli.mjs'
if (-not (Test-Path -LiteralPath $tsxPath -PathType Leaf)) { throw 'Project dependencies are missing' }
if ($ValidateOnly) { Write-Output 'Startup configuration, Node and production build verified.'; exit 0 }

$hashProvider = [Security.Cryptography.SHA256]::Create()
try { $projectHash = ([BitConverter]::ToString($hashProvider.ComputeHash([Text.Encoding]::UTF8.GetBytes($projectRoot)))).Replace('-','').Substring(0,16) }
finally { $hashProvider.Dispose() }
$mutex = [Threading.Mutex]::new($false,('Local\MacroEconomyDashboard-' + $projectHash))
$ownsMutex = $false
try {
 try { $ownsMutex = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $ownsMutex = $true }
 if (-not $ownsMutex) { exit 0 }
 $env:NEXT_DIST_DIR = [string]$config.buildDirectory
 $env:PORT = '3000'
 Remove-Item Env:RUN_ONCE -ErrorAction SilentlyContinue
 while ($true) {
  $healthPath = Join-Path $reportPath 'startup-health.json'
  if (Test-Path -LiteralPath $healthPath) {
   $previous = $null
   try {
    $healthText = Get-Content -LiteralPath $healthPath -Raw
    if (-not [string]::IsNullOrWhiteSpace($healthText)) { $previous = $healthText | ConvertFrom-Json }
   } catch {
    # A partial health record must not prevent the dashboard supervisor from recovering.
   }
   if ($previous -and $previous.supervisorPid) {
    $existing = Get-Process -Id $previous.supervisorPid -ErrorAction SilentlyContinue
    if ($existing -and $previous.supervisorStartTime -and $existing.StartTime.ToUniversalTime().ToString('o') -eq $previous.supervisorStartTime) {
     # A restarted task can rejoin its own surviving supervisor without duplicating workers.
     $existing.WaitForExit()
     continue
    }
   }
  }
  $portProbe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,3000)
  $env:MACRO_SKIP_DASHBOARD = '0'
  if (Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction SilentlyContinue) { $env:MACRO_SKIP_DASHBOARD = '1' }
  else { try { $portProbe.Start() } catch { $env:MACRO_SKIP_DASHBOARD = '1' } finally { $portProbe.Stop() } }
  $stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
  $stdoutPath = Join-Path $reportPath ('startup-' + $stamp + '.out.log')
  $stderrPath = Join-Path $reportPath ('startup-' + $stamp + '.err.log')
  $child = Start-Process -FilePath $nodePath -ArgumentList @('node_modules/tsx/dist/cli.mjs','scripts/start-production.ts') -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath -PassThru
  @{supervisorPid=$child.Id;supervisorStartTime=$child.StartTime.ToUniversalTime().ToString('o');startedAt=[DateTime]::UtcNow.ToString('o');buildDirectory=$env:NEXT_DIST_DIR;existingDashboard=($env:MACRO_SKIP_DASHBOARD -eq '1');stdout=$stdoutPath;stderr=$stderrPath} | ConvertTo-Json | Set-Content -LiteralPath $healthPath
  $child.WaitForExit()
  Start-Sleep -Seconds 30
 }
} finally {
 if ($ownsMutex) { $mutex.ReleaseMutex() }
 $mutex.Dispose()
}
